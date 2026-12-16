"""
Fixture Flask application for BugHunter integration testing.
Seeded with known defects for deterministic testing.
"""

from __future__ import annotations

import os
from flask import Flask, jsonify, render_template_string, request

app = Flask(__name__)
app.secret_key = os.getenv("FLASK_SECRET_KEY", "test-secret-key")

# ── Templates ────────────────────────────────────────────────────────────────

INDEX_HTML = """
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <title>BugHunter Test App</title>
    <style>body { font-family: sans-serif; padding: 2rem; } a { display: block; margin: 0.5rem 0; }</style>
</head>
<body>
    <h1>BugHunter Test Application</h1>
    <p>Seeded defects for integration testing.</p>
    <nav>
        <a href="/clean">Clean Page (no bugs)</a>
        <a href="/broken-image">Broken Image</a>
        <a href="/console-error">Console Error</a>
        <a href="/network-error">Network Error (500)</a>
        <a href="/form-validation">Form Validation</a>
        <a href="/accessibility">Accessibility Issues</a>
        <a href="/flaky">Flaky Endpoint (fails 1/3)</a>
    </nav>
</body>
</html>
"""

CLEAN_HTML = """
<!DOCTYPE html>
<html lang="en">
<head><meta charset="UTF-8"><title>Clean Page</title></head>
<body>
    <h1>Clean Page</h1>
    <p>This page has no seeded defects.</p>
    <img src="data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==" alt="Valid 1x1 pixel">
    <button id="safe-btn">Safe Button</button>
    <form action="/echo" method="get"><input name="q" placeholder="Search"><button type="submit">Search</button></form>
</body>
</html>
"""

BROKEN_IMAGE_HTML = """
<!DOCTYPE html>
<html lang="en">
<head><meta charset="UTF-8"><title>Broken Image</title></head>
<body>
    <h1>Broken Image Page</h1>
    <!-- Missing src attribute -->
    <img id="missing-src" alt="Missing src">
    <!-- 404 image -->
    <img id="not-found" src="/nonexistent-image.png" alt="404 image">
    <!-- Zero dimension (invalid data URI) -->
    <img id="zero-dim" src="data:image/png;base64,invalid" alt="Zero dimensions">
    <!-- Valid image for contrast -->
    <img id="valid-img" src="data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==" alt="Valid">
</body>
</html>
"""

CONSOLE_ERROR_HTML = """
<!DOCTYPE html>
<html lang="en">
<head><meta charset="UTF-8"><title>Console Error</title></head>
<body>
    <h1>Console Error Page</h1>
    <script>
        // Uncaught ReferenceError
        console.error("This is a seeded console error");
        throw new Error("Seeded uncaught exception");
    </script>
    <p>Check console for errors.</p>
</body>
</html>
"""

NETWORK_ERROR_HTML = """
<!DOCTYPE html>
<html lang="en">
<head><meta charset="UTF-8"><title>Network Error</title></head>
<body>
    <h1>Network Error Page</h1>
    <button id="trigger-500">Trigger 500 Error</button>
    <button id="trigger-404">Trigger 404 Error</button>
    <script>
        document.getElementById('trigger-500').onclick = () => fetch('/api/fail-500');
        document.getElementById('trigger-404').onclick = () => fetch('/api/fail-404');
    </script>
</body>
</html>
"""

FORM_VALIDATION_HTML = """
<!DOCTYPE html>
<html lang="en">
<head><meta charset="UTF-8"><title>Form Validation</title></head>
<body>
    <h1>Form Validation Page</h1>
    <!-- Form with missing label -->
    <form id="bad-form" action="/echo" method="get">
        <input type="text" name="no-label" placeholder="No label here">
        <button type="submit">Submit</button>
    </form>
    <!-- Form with aria-invalid but no error message -->
    <form id="aria-invalid-form" action="/echo" method="get">
        <input type="email" name="email" aria-invalid="true" id="email-field">
        <button type="submit">Submit</button>
    </form>
    <!-- HTML5 validation -->
    <form id="html5-form" action="/echo" method="get">
        <input type="email" name="email" required id="email2">
        <input type="number" name="age" min="18" max="100" required id="age-field">
        <button type="submit">Submit</button>
    </form>
    <!-- Visible error message -->
    <div class="error" role="alert" id="visible-error">This is a visible error message</div>
</body>
</html>
"""

ACCESSIBILITY_HTML = """
<!DOCTYPE html>
<html lang="en">
<head><meta charset="UTF-8"><title>Accessibility Issues</title></head>
<body>
    <h1>Accessibility Issues Page</h1>
    <!-- Missing alt text -->
    <img src="data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==">
    <!-- Button with no accessible name -->
    <button id="unlabeled-btn"></button>
    <!-- Input without label -->
    <input type="text" name="no-label-2" placeholder="No label">
    <!-- Low contrast (simulated via style) -->
    <p style="color: #999; background: #fff;">Low contrast text</p>
</body>
</html>
"""

# ── Routes ───────────────────────────────────────────────────────────────────

@app.route("/")
def index():
    return render_template_string(INDEX_HTML)

@app.route("/clean")
def clean():
    return render_template_string(CLEAN_HTML)

@app.route("/broken-image")
def broken_image():
    return render_template_string(BROKEN_IMAGE_HTML)

@app.route("/console-error")
def console_error():
    return render_template_string(CONSOLE_ERROR_HTML)

@app.route("/network-error")
def network_error():
    return render_template_string(NETWORK_ERROR_HTML)

@app.route("/form-validation")
def form_validation():
    return render_template_string(FORM_VALIDATION_HTML)

@app.route("/accessibility")
def accessibility():
    return render_template_string(ACCESSIBILITY_HTML)

@app.route("/flaky")
def flaky():
    return render_template_string("""
<!DOCTYPE html>
<html><head><title>Flaky</title></head>
<body><h1>Flaky Page</h1><button id="trigger-flaky">Call Flaky API</button>
<script>document.getElementById('trigger-flaky').onclick = () => fetch('/api/flaky');</script>
</body></html>
""")

# API endpoints for network error testing
@app.route("/api/fail-500")
def api_fail_500():
    return jsonify({"error": "Internal server error"}), 500

@app.route("/api/fail-404")
def api_fail_404():
    return jsonify({"error": "Not found"}), 404

# Flaky endpoint - fails 1/3 of the time
_flaky_counter = 0

@app.route("/api/flaky")
def api_flaky():
    global _flaky_counter
    _flaky_counter += 1
    if _flaky_counter % 3 == 0:
        return jsonify({"error": "Flaky failure"}), 500
    return jsonify({"status": "ok", "counter": _flaky_counter})

# Echo endpoint for form submissions
@app.route("/echo")
def echo():
    return jsonify(dict(request.args))

if __name__ == "__main__":
    port = int(os.getenv("FLASK_PORT", "5000"))
    app.run(host="0.0.0.0", port=port, debug=False)