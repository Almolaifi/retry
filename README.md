# Cluster Board

A small app that shows what runs in our Kubernetes cluster. Read it with `curl`.

- `app.py`: the app (Python, no extra packages). It listens on port 8080
- `Dockerfile`: builds the image `DOCKERHUB_USER/cluster-board:1.0`
- `k8s/`: the files for the cluster, namespace `board-ns`
