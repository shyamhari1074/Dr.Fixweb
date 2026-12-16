"""
Simple HTTP server for BugHunter demo site.
Serves files from the demo/buggy_site directory.
Usage: python serve_demo.py [port]
Default port: 8000
"""

import http.server
import os
import sys
import threading
import webbrowser

DEFAULT_PORT = 8000
DEMO_DIR = r"C:\Users\SHYAM HARI\Desktop\Project main\demo\buggy_site"

class DemoHandler(http.server.SimpleHTTPRequestHandler):
    """Serve demo site files."""
    
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=DEMO_DIR, **kwargs)
    
    def log_message(self, format, *args):
        """Suppress default logging for cleaner output."""
        pass

def main():
    port = DEFAULT_PORT
    if len(sys.argv) > 1:
        try:
            port = int(sys.argv[1])
        except ValueError:
            print(f"Invalid port: {sys.argv[1]}, using default {port}")
    
    server_address = ('', port)
    httpd = http.server.HTTPServer(server_address, DemoHandler)
    
    # Suppress the class-level log_message, use instance method
    import types
    DemoHandler.log_message = types.MethodType(lambda self, format, *args: None, DemoHandler)
    
    print(f"\n=== BugHunter Demo Server ===")
    print(f"Serving from: {DEMO_DIR}")
    print(f"URL: http://localhost:{port}/")
    print(f"Ctrl+C to stop")
    print()
    
    # Open browser automatically
    def open_browser():
        import time
        time.sleep(1)
        webbrowser.open(f'http://localhost:{port}/')
    
    browser_thread = threading.Thread(target=open_browser, daemon=True)
    browser_thread.start()
    
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping server...")
        httpd.shutdown()

if __name__ == "__main__":
    main()