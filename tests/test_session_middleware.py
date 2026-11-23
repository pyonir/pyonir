# import time
# import pytest
# from fastapi import FastAPI, Request
# from starlette.testclient import TestClient
# from middleware import ASGISessionMiddleware
#
# @pytest.fixture
# def app():
#     """Create a test FastAPI app wrapped with ASGISessionMiddleware."""
#     app = FastAPI()
#
#     @app.get("/set")
#     def set_session(request: Request):
#         request.scope["session"]["user"] = "alice"
#         return {"status": "ok"}
#
#     @app.get("/get")
#     def get_session(request: Request):
#         return {"user": request.scope["session"].get("user")}
#
#     @app.delete("/clear")
#     def clear_session(request: Request):
#         request.scope["session"].clear()
#         return {"status": "cleared"}
#
#     # Wrap with a short max_age (2 seconds) for TTL testing
#     return ASGISessionMiddleware(app, secret_key="super-secret-test-key", max_age=2)
#
# def test_valid_session_roundtrip(app):
#     """Test that a session can be written and read back successfully."""
#     client = TestClient(app)
#
#     # 1. Initially, session should be empty
#     response = client.get("/get")
#     assert response.json() == {"user": None}
#
#     # 2. Set session value
#     response = client.get("/set")
#     assert response.status_code == 200
#     assert "granian_session" in client.cookies
#
#     # 3. Read back session value in a subsequent request
#     response = client.get("/get")
#     assert response.json() == {"user": "alice"}
#
# def test_expired_token(app):
#     """Test that tokens older than max_age are rejected and wiped."""
#     client = TestClient(app)
#
#     # Set session
#     client.get("/set")
#     assert "granian_session" in client.cookies
#
#     # Wait for the TTL (2 seconds configured in fixture) to expire
#     time.sleep(2.2)
#
#     # Request should fail validation, return empty user, and set a delete cookie
#     response = client.get("/get")
#     assert response.json() == {"user": None}
#
#     # Check that a deletion header / cleared cookie was returned
#     # (The middleware issues a Max-Age=0 or delete cookie on invalid/expired load)
#     assert response.cookies.get("granian_session", "") == ""
#
# def test_tampered_signature(app):
#     """Test that a maliciously modified cookie string fails validation gracefully."""
#     client = TestClient(app)
#
#     # Set a valid session first
#     client.get("/set")
#     valid_cookie_value = client.cookies.get("granian_session")
#     assert valid_cookie_value is not None
#
#     # Tamper with the token by modifying characters in the middle
#     tampered_value = valid_cookie_value[:-5] + "XXXXX"
#     client.cookies.set("granian_session", tampered_value)
#
#     # Request with tampered token should be treated as an invalid cookie,
#     # returning an empty session instead of throwing a server 500 error.
#     response = client.get("/get")
#     assert response.json() == {"user": None}