# vogel-frame-client

The client runs in the Docker image as UID/GID `10001` and stores its ETag
cache under `/data/etag.txt`. Mount `/data` as a writable volume; the container
otherwise only needs `/tmp` for temporary files.

Required environment variables:

- `FRAME_URL`: HTTPS URL serving a PNG frame.
- `API_TOKEN`: sent as an HTTP Bearer token.

Optional environment variables:

- `POLL_INTERVAL_SECONDS` (default `60`, minimum `10`)
- `REQUEST_TIMEOUT_SECONDS` (default `20`, minimum `5`)
- `ROTATE_180` (default `false`)
- `FORCE_REFRESH_ON_START` (default `false`)
- `DATA_DIR` (default `/data`; must be under `/data` or `/tmp`)

Run the hardware-independent tests with
`PYTHONPATH=src python -m unittest discover -s tests`.