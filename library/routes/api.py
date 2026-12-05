from flask import Blueprint, Response, abort, jsonify, request
from flask_login import login_required

from ..services import find_copy, find_member
from ..utils import barcode_svg

bp = Blueprint("api", __name__)


@bp.route("/barcode/<value>.svg")
@login_required
def barcode_image(value):
    if not value or len(value) > 40 or not value.isascii():
        abort(404)
    h = request.args.get("h", type=float) or 12.0
    svg = barcode_svg(value, module_height=max(5.0, min(h, 30.0)), text=request.args.get("text") != "0")
    return Response(svg, mimetype="image/svg+xml", headers={"Cache-Control": "public, max-age=86400"})


@bp.route("/api/lookup")
@login_required
def lookup():
    """يستخدمه الماسح للتعرف على الباركود قبل الإرسال."""
    code = request.args.get("code", "")
    c = find_copy(code)
    if c:
        return jsonify(kind="copy", barcode=c.barcode, title=c.book.title, status=c.status_label)
    m = find_member(code)
    if m:
        return jsonify(kind="member", barcode=m.barcode, name=m.name, code=m.code)
    return jsonify(kind=None), 404
