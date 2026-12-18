# NEREUS Urban – worker dashboard (MASTYA Marine Systems)
    pip install -r requirements.txt
    python app.py        # http://localhost:5000
Phone testing: browsers only allow geolocation/camera on https or localhost, so use a tunnel (e.g. `ngrok http 5000`).
YOLO: put weights at models/waste.pt (or set WASTE_MODEL) and `pip install ultralytics`. Without weights an OpenCV
clutter heuristic is used and labelled as such in results.
Demo user is worker #1 (see WORKER_ID in app.py) – replace with real login before deployment.
