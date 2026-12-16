"""Start demo HTTP server for BugHunter college presentation."""
import http.server
import threading
import time
import webbrowser
import os

DEMO_DIR = r"C:\Users\SHYAM HARI\Desktop\Project main\demo\buggy_site"
PORT = 8000

class DemoHandler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=DEMO_DIR, **kwargs)
    def log_message(self, format, *args):
        pass

def main():
    server_address = ("", PORT)
    httpd = http.server.HTTPServer(server_address, DemoHandler)
    
    # Open browser after 1 second
    def open_browser():
        time.sleep(1)
        webbrowser.open(f"http://127.0.0.1:{PORT}/")
    
    browser_thread = threading.Thread(target=open_browser, daemon=True)
    browser_thread.start()
    
    print(f"\n=== BugHunter Demo Server ===")
    print(f"Serving from: {DEMO_DIR}")
    print(f"URL: http://127.0.0.1:{PORT}/")
    print(f"Ctrl+C to stop\n")
    
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping server...")
        httpd.shutdown()

if __name__ == "__main__":
    main()