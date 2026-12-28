#!/usr/bin/env python3
"""Cluster Board: shows what runs in the cluster, as plain text for curl.

Python standard library only. The app asks the Kubernetes API with the
token of its own ServiceAccount, so RBAC decides what it may see and do.

  GET  /         the board
  GET  /healthz  "ok", for the Kubernetes probes
  POST /restart  fields: pod, password. Deletes one pod of its namespace

Settings: TITLE, TEAM, ENVIRONMENT      Password: ADMIN_PASSWORD
"""
import hmac
import json
import os
import re
import signal
import socket
import ssl
import sys
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs

PORT = 8080
SA = "/var/run/secrets/kubernetes.io/serviceaccount"
API = "https://kubernetes.default.svc"
PASSWORD = os.environ.get("ADMIN_PASSWORD", "")


def read(path):
    try:
        with open(path) as f:
            return f.read().strip()
    except OSError:
        return ""


NAMESPACE = read(f"{SA}/namespace") or "unknown"


def kube(method, path, body=None):
    """Call the Kubernetes API. Returns (HTTP status, answer)."""
    req = urllib.request.Request(
        API + path, method=method,
        data=json.dumps(body).encode() if body else None,
        headers={"Authorization": "Bearer " + read(f"{SA}/token"),
                 "Content-Type": "application/json"})
    try:
        ctx = ssl.create_default_context(cafile=f"{SA}/ca.crt")
        with urllib.request.urlopen(req, timeout=5, context=ctx) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.load(e)
        except ValueError:
            return e.code, {"message": str(e)}
    except (OSError, ValueError) as e:
        return 0, {"message": str(e)}


def problem(status, answer):
    return f"{status} {answer.get('reason', '')}: {answer.get('message', '')}"


def board():
    title, team, env = (os.environ.get(k, "") for k in
                        ("TITLE", "TEAM", "ENVIRONMENT"))
    checks, details = [], []

    ok = bool(title and team and env)
    checks.append((ok, "Settings", "title, team and environment are set" if ok
                   else "title, team or environment is missing"))
    checks.append((bool(PASSWORD), "Admin password",
                   "a password is set" if PASSWORD else "no password is set"))

    code, ans = kube("GET", f"/api/v1/namespaces/{NAMESPACE}/pods")
    if code == 200:
        checks.append((True, "My namespace", f"{len(ans['items'])} pods"))
        details.append(f"Pods in {NAMESPACE}:")
        for p in ans["items"]:
            phase = "Terminating" if p["metadata"].get("deletionTimestamp") \
                else p["status"].get("phase", "?")
            details.append(f"  {p['metadata']['name']:<34} {phase:<12} "
                           f"{p['spec'].get('nodeName', '')}")
    else:
        checks.append((False, "My namespace", problem(code, ans)))

    code, nodes = kube("GET", "/api/v1/nodes")
    code2, pods = kube("GET", "/api/v1/pods")
    if code == code2 == 200:
        count = {}
        for p in pods["items"]:
            ns = p["metadata"]["namespace"]
            count[ns] = count.get(ns, 0) + 1
        checks.append((True, "Whole cluster", f"{len(nodes['items'])} nodes, "
                       f"{len(pods['items'])} pods"))
        details += ["", "Pods in every namespace:"]
        details += [f"  {ns:<34} {n}" for ns, n in sorted(count.items())]
    else:
        checks.append((False, "Whole cluster", problem(code, nodes)
                       if code != 200 else problem(code2, pods)))

    # "May I do everything, everywhere?" The good answer is no.
    code, ans = kube(
        "POST", "/apis/authorization.k8s.io/v1/selfsubjectaccessreviews",
        {"apiVersion": "authorization.k8s.io/v1",
         "kind": "SelfSubjectAccessReview",
         "spec": {"resourceAttributes":
                  {"verb": "*", "group": "*", "resource": "*"}}})
    if code != 201:
        checks.append((False, "Least privilege", problem(code, ans)))
    elif ans.get("status", {}).get("allowed"):
        checks.append((False, "Least privilege",
                       "DANGER: this app may do EVERYTHING in the cluster"))
    else:
        checks.append((True, "Least privilege", "the app is not cluster-admin"))

    lines = [f"=== {title or 'Cluster Board (no title)'} ===",
             f"team: {team or '?'} | environment: {env or '?'} | "
             f"namespace: {NAMESPACE}",
             f"answered by pod: {socket.gethostname()}", ""]
    for i, (ok, name, text) in enumerate(checks, 1):
        lines.append(f"[{' OK ' if ok else 'TODO'}] {i}. {name + ':':<16} {text}")
    return "\n".join(lines + ([""] + details if details else [])) + "\n"


def restart(pod, password):
    if not PASSWORD:
        return 503, "No admin password is set.\n"
    if not hmac.compare_digest(password.encode(), PASSWORD.encode()):
        return 401, "401 Wrong password.\n"
    if not re.fullmatch(r"[a-z0-9]([-a-z0-9.]{0,251}[a-z0-9])?", pod):
        return 400, "400 Bad pod name.\n"
    code, ans = kube("DELETE", f"/api/v1/namespaces/{NAMESPACE}/pods/{pod}")
    if code in (200, 202):
        return 200, f"OK: {pod} is deleted. Kubernetes starts a new one.\n"
    return code or 502, "The password is right, but Kubernetes says:\n" \
        + problem(code, ans) + "\n"


class Handler(BaseHTTPRequestHandler):
    def send(self, code, body):
        body = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/":
            self.send(200, board())
        elif self.path == "/healthz":
            self.send(200, "ok\n")
        else:
            self.send(404, "404 not found\n")

    def do_POST(self):
        if self.path != "/restart":
            return self.send(404, "404 not found\n")
        try:
            size = max(0, min(int(self.headers.get("Content-Length", 0)), 4096))
            form = parse_qs(self.rfile.read(size).decode())
        except ValueError:
            return self.send(400, "400 bad request\n")
        self.send(*restart(form.get("pod", [""])[0],
                           form.get("password", [""])[0]))

    def log_message(self, fmt, *args):
        if self.path != "/healthz":
            print(self.address_string(), fmt % args, flush=True)


if __name__ == "__main__":
    # stop at once when Kubernetes asks, instead of after 30 seconds
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    print(f"Cluster Board on port {PORT}, namespace {NAMESPACE}", flush=True)
    ThreadingHTTPServer(("", PORT), Handler).serve_forever()
