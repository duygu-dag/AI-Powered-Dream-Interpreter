"""Consistent JSON error responses for every /api/ route.

Every API error has the same shape:

    {"error": "not_found", "message": "Dream not found."}
    {"error": "validation_error", "message": "...", "field": "content"}

`error` is a stable code for program logic, `message` is text for people and
`field` (optional) names the invalid input. HTML pages keep Flask's normal
error pages.
"""
from flask import jsonify, request
from werkzeug.exceptions import HTTPException

from .models import DuplicateUserError, ValidationError


def error_response(status, error, message, **details):
    """Build a JSON error response. Other modules may use it for their own errors."""
    response = jsonify(error=error, message=message, **details)
    response.status_code = status
    return response


def _is_api_request():
    return request.path.startswith("/api/")


def register_error_handlers(app):
    @app.errorhandler(HTTPException)
    def handle_http_error(error):
        """401, 404, 405, 413, 415, 500 ... become JSON for API requests."""
        if not _is_api_request():
            return error
        code = error.name.lower().replace(" ", "_")  # "Not Found" -> "not_found"
        response = error_response(error.code, code, error.description)
        for header, value in error.get_headers():     # keep e.g. "Allow" on 405
            if header.lower() != "content-type":
                response.headers[header] = value
        return response

    @app.errorhandler(ValidationError)
    def handle_validation_error(error):
        """Invalid input becomes 400; an already registered username/e-mail 409."""
        if isinstance(error, DuplicateUserError):
            status, code = 409, "conflict"
        else:
            status, code = 400, "validation_error"
        if not _is_api_request():
            return str(error), status
        details = {"field": error.field} if error.field else {}
        return error_response(status, code, str(error), **details)
