"""Supplier enquiries, message history, and notifications."""

from flask import Blueprint, abort, flash, jsonify, redirect, render_template, request, url_for
from sqlalchemy import or_

from backend.models import Message, Notification, User, db
from backend.utils import clean_text, current_user, login_required, safe_next, utcnow

messaging_bp = Blueprint("messaging", __name__)


def notify(user_id, message, link="", demo_key=None):
    if demo_key and Notification.query.filter_by(demo_key=demo_key).first():
        return Notification.query.filter_by(demo_key=demo_key).first()
    note = Notification(user_id=user_id, message=message[:300], link=(link or "")[:300], demo_key=demo_key)
    db.session.add(note)
    return note


def add_message(sender_id, recipient_id, body, subject="", request_id=None, offer_id=None, demo_key=None):
    if demo_key:
        existing = Message.query.filter_by(demo_key=demo_key).first()
        if existing:
            return existing
    msg = Message(
        sender_id=sender_id,
        recipient_id=recipient_id,
        subject=(subject or "")[:160],
        body=body,
        request_id=request_id,
        offer_id=offer_id,
        demo_key=demo_key,
        is_read=False,
        created_at=utcnow(),
    )
    db.session.add(msg)
    return msg


def conversation_summaries(user):
    messages = Message.query.filter(or_(Message.sender_id == user.id, Message.recipient_id == user.id)).order_by(Message.created_at.desc()).all()
    threads = {}
    for msg in messages:
        other_id = msg.recipient_id if msg.sender_id == user.id else msg.sender_id
        bucket = threads.get(other_id)
        if bucket is None:
            other = msg.recipient if msg.sender_id == user.id else msg.sender
            bucket = {"other": other, "other_id": other_id, "last": msg, "unread": 0}
            threads[other_id] = bucket
        if msg.recipient_id == user.id and not msg.is_read:
            bucket["unread"] += 1
    return list(threads.values())


def deliver_message(sender, recipient_id, body, subject="", request_id=None):
    recipient = db.session.get(User, recipient_id)
    if recipient is None:
        return None, "That business could not be found."
    if recipient.id == sender.id:
        return None, "You cannot send a message to your own business."
    text = clean_text(body, 4000)
    if len(text) < 2:
        return None, "Write a message before sending."
    title = clean_text(subject, 160)
    if request_id and not title:
        from backend.models import PartRequest

        part_request = db.session.get(PartRequest, request_id)
        if part_request:
            title = f"Enquiry: {part_request.part_name}"[:160]
    msg = add_message(sender.id, recipient.id, text, subject=title or "Enquiry", request_id=request_id)
    notify(recipient.id, f"New message from {sender.business_name}.", url_for("messaging.thread", other_id=sender.id))
    db.session.commit()
    return msg, None


@messaging_bp.route("/messages", methods=["GET", "POST"])
@login_required
def messages():
    user = current_user()
    if request.method == "POST":
        recipient_id = request.form.get("recipient_id", type=int)
        request_id = request.form.get("request_id", type=int)
        msg, error = deliver_message(
            user,
            recipient_id,
            request.form.get("body"),
            request.form.get("subject", ""),
            request_id,
        )
        if error:
            flash(error, "error")
            return redirect(request.form.get("return_to") and safe_next(request.form.get("return_to")) or url_for("messaging.messages"))
        flash("Message sent.", "success")
        return redirect(url_for("messaging.thread", other_id=msg.recipient_id))
    threads = conversation_summaries(user)
    return render_template("messages.html", threads=threads, thread_messages=[], partner=None)


@messaging_bp.route("/messages/<int:other_id>", methods=["GET", "POST"])
@login_required
def thread(other_id):
    user = current_user()
    partner = db.session.get(User, other_id)
    if partner is None or partner.id == user.id:
        abort(404)
    if request.method == "POST":
        msg, error = deliver_message(user, partner.id, request.form.get("body"), request.form.get("subject", "Reply"))
        if error:
            flash(error, "error")
        else:
            flash("Message sent.", "success")
        return redirect(url_for("messaging.thread", other_id=partner.id))
    Message.query.filter_by(sender_id=partner.id, recipient_id=user.id, is_read=False).update({Message.is_read: True})
    db.session.commit()
    thread_messages = Message.query.filter(
        or_(
            (Message.sender_id == user.id) & (Message.recipient_id == partner.id),
            (Message.sender_id == partner.id) & (Message.recipient_id == user.id),
        )
    ).order_by(Message.created_at.asc()).all()
    return render_template("messages.html", threads=conversation_summaries(user), thread_messages=thread_messages, partner=partner)


@messaging_bp.route("/api/notifications/count")
@login_required
def notification_count():
    user = current_user()
    return jsonify({
        "notifications": Notification.query.filter_by(user_id=user.id, is_read=False).count(),
        "messages": Message.query.filter_by(recipient_id=user.id, is_read=False).count(),
    })


@messaging_bp.route("/notifications/<int:note_id>")
@login_required
def open_notification(note_id):
    user = current_user()
    note = db.session.get(Notification, note_id)
    if note is None or note.user_id != user.id:
        abort(404)
    note.is_read = True
    db.session.commit()
    return redirect(safe_next(note.link) or url_for("messaging.messages"))
