"""Start a loopback-only Studio instance from the Windows launcher."""
from pathlib import Path
import webbrowser

from .server import StudioServer


def main():
    with StudioServer(0, Path("outputs/full")) as server:
        url = f"http://127.0.0.1:{server.server_port}/"
        print(f"Chomp-Chomp Studio   {url}\nKeep this window open. Press Ctrl+C to stop.", flush=True)
        webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            if server.manager.active:
                server.manager.stop_tree(server.manager.active)


if __name__ == "__main__":
    main()
