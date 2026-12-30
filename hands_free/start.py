"""Entry point installed for the dedicated local macOS account only."""
import os
import socket
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PORT = 8767


def configure():
    os.umask(0o077)
    os.chdir(ROOT / 'vlm')
    sys.path.insert(0, str(ROOT / 'vlm'))
    for key in ('ZIGGY_COSMOS_DEMO', 'VLM_BENCHMARK_REVIEW_DIR', 'ZIGGY_DATA_DIR'):
        os.environ.pop(key, None)
    os.environ.update(HF_HOME=str(ROOT / 'vlm/models/huggingface'), HF_HUB_OFFLINE='1',
                      HF_HUB_DISABLE_TELEMETRY='1', DO_NOT_TRACK='1',
                      VLM_AUTOLOAD_DEFAULTS='1', VLM_PORT=str(PORT),
                      ZIGGY_REACHY_HOST='10.77.0.2', ZIGGY_ETHERNET_IP='10.77.0.1',
                      NO_PROXY='127.0.0.1,localhost,10.77.0.2')


def main():
    configure()
    import uvicorn
    from companion_service import Supervisor, attach
    # Reserve loopback before importing the models. Never take over a manual session.
    with socket.socket() as listener:
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        listener.bind(('127.0.0.1', PORT))
        import app
        if not (ROOT / 'installed').is_file():
            raise RuntimeError('Use the dedicated account installer first')
        worker = Supervisor(app, ROOT, PORT)
        server = uvicorn.Server(uvicorn.Config(attach(app, worker), host='127.0.0.1',
                               port=PORT, access_log=False, log_level='warning',
                               timeout_graceful_shutdown=12))
        server.run(sockets=[listener])


if __name__ == '__main__':
    main()
