"""
Rotas Públicas Controladas da Sandbox LLM Experimental (/api/experiment/*)
Autenticação por PIN individual pseudonimizado (XXX-XXX) com token stateless X-Sandbox-Token.
"""

from flask import Blueprint, jsonify, request
from ..services.experiment_sandbox_service import ExperimentSandboxService

experiment_bp = Blueprint("experiment", __name__)


def _get_sandbox_token():
    header_token = request.headers.get("X-Sandbox-Token")
    if header_token:
        return header_token.strip()
    auth = request.headers.get("Authorization", "")
    if auth.startswith("Bearer "):
        return auth[7:].strip()
    return None


@experiment_bp.route("/sandbox/auth", methods=["POST"])
def sandbox_auth():
    data = request.get_json(silent=True) or {}
    result, err, status = ExperimentSandboxService.authenticate_pin(data.get("pin"))
    if err:
        return jsonify(err), status
    return jsonify(result), status


@experiment_bp.route("/sandbox/session", methods=["GET"])
def sandbox_get_session():
    pin_record, err, status = ExperimentSandboxService.resolve_pin_from_token(_get_sandbox_token())
    if err:
        return jsonify(err), status
    return jsonify(ExperimentSandboxService.build_client_payload(pin_record)), 200


@experiment_bp.route("/sandbox/chat", methods=["POST"])
def sandbox_chat():
    pin_record, err, status = ExperimentSandboxService.resolve_pin_from_token(_get_sandbox_token())
    if err:
        return jsonify(err), status

    data = request.get_json(silent=True) or {}
    result, err, status = ExperimentSandboxService.send_chat_turn(
        pin_record=pin_record,
        prompt_text=data.get("prompt"),
        client_thinking_time_ms=data.get("client_thinking_time_ms"),
    )
    if err:
        return jsonify(err), status
    return jsonify(result), status


@experiment_bp.route("/sandbox/feedback", methods=["POST"])
def sandbox_feedback():
    pin_record, err, status = ExperimentSandboxService.resolve_pin_from_token(_get_sandbox_token())
    if err:
        return jsonify(err), status

    data = request.get_json(silent=True) or {}
    result, err, status = ExperimentSandboxService.record_turn_feedback(
        pin_record=pin_record,
        turn_number=data.get("turn_number"),
        rating=data.get("rating"),
    )
    if err:
        return jsonify(err), status
    return jsonify(result), status


@experiment_bp.route("/sandbox/telemetry", methods=["POST"])
def sandbox_telemetry():
    pin_record, err, status = ExperimentSandboxService.resolve_pin_from_token(_get_sandbox_token())
    if err:
        return jsonify(err), status

    data = request.get_json(silent=True) or {}
    result, err, status = ExperimentSandboxService.record_telemetry_event(
        pin_record=pin_record,
        event_type=data.get("event_type"),
        details=data.get("details"),
    )
    if err:
        return jsonify(err), status
    return jsonify(result), status


@experiment_bp.route("/sandbox/artifact", methods=["POST"])
def sandbox_artifact():
    pin_record, err, status = ExperimentSandboxService.resolve_pin_from_token(_get_sandbox_token())
    if err:
        return jsonify(err), status

    data = request.get_json(silent=True) or {}
    result, err, status = ExperimentSandboxService.save_or_submit_artifact(pin_record, data)
    if err:
        return jsonify(err), status
    return jsonify(result), status
