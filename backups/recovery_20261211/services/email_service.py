"""
services/email_service.py — Branded HTML & Plain-Text Email Delivery (SMTP)
===========================================================================
Supports Gmail SMTP with App Password (development) and configurable SMTP /
transactional email providers for production. Never fakes success when SMTP
is unconfigured or fails.
"""

import os
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from html import escape


def _smtp_config():
    host = (os.getenv("SMTP_HOST") or "").strip()
    port = int(os.getenv("SMTP_PORT") or "587")
    username = (os.getenv("SMTP_USERNAME") or "").strip()
    password = (os.getenv("SMTP_PASSWORD") or "").strip()
    use_tls = (os.getenv("SMTP_USE_TLS") or "true").strip().lower() in ("1", "true", "yes")
    from_email = (os.getenv("SMTP_FROM_EMAIL") or username or "").strip()
    from_name = (os.getenv("SMTP_FROM_NAME") or "GOMZI BOB PRO").strip()
    return {
        "host": host,
        "port": port,
        "username": username,
        "password": password,
        "use_tls": use_tls,
        "from_email": from_email,
        "from_name": from_name,
    }


def is_smtp_configured() -> bool:
    cfg = _smtp_config()
    return bool(cfg["host"] and cfg["from_email"] and (not cfg["username"] or cfg["password"]))


def _render_branded_email(title: str, preheader: str, body_html: str) -> str:
    app_url = (os.getenv("APP_BASE_URL") or "").rstrip("/")
    logo_src = f"{app_url}/static/assets/gomzi_logo.png" if app_url else ""
    logo_block = (
        f'<img src="{escape(logo_src)}" alt="GOMZI Life Science LLP" style="height:34px;width:auto;display:block;" />'
        if logo_src
        else '<span style="font-size:18px;font-weight:800;color:#202820;letter-spacing:-0.02em;">GOMZI <span style="color:#9BC028;">BOB PRO</span></span>'
    )
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{escape(title)}</title>
</head>
<body style="margin:0;padding:0;background-color:#FAFCF7;font-family:Inter,-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;color:#202820;">
  <div style="display:none;max-height:0;overflow:hidden;opacity:0;">{escape(preheader)}</div>
  <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="background-color:#FAFCF7;padding:32px 16px;">
    <tr>
      <td align="center">
        <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="max-width:560px;background-color:#FFFFFF;border:1px solid #E2E8DA;border-radius:18px;overflow:hidden;">
          <tr>
            <td style="padding:24px 32px;background-color:#F5F8EF;border-bottom:1px solid #E2E8DA;">
              <table role="presentation" width="100%" cellspacing="0" cellpadding="0">
                <tr>
                  <td>{logo_block}</td>
                  <td align="right" style="font-size:12px;font-weight:600;color:#687264;">AI Packaging Studio</td>
                </tr>
              </table>
            </td>
          </tr>
          <tr>
            <td style="padding:32px;">
              {body_html}
            </td>
          </tr>
          <tr>
            <td style="padding:18px 32px;background-color:#F5F8EF;border-top:1px solid #E2E8DA;font-size:12px;color:#687264;line-height:1.5;">
              GOMZI Life Science LLP · GOMZI BOB PRO®<br />
              If you did not request this email, you can safely ignore it or contact your administrator.
            </td>
          </tr>
        </table>
      </td>
    </tr>
  </table>
</body>
</html>"""


def send_email(to_email: str, subject: str, html_body: str, text_body: str):
    """
    Send a real email via SMTP.
    Returns (True, "") on success or (False, error_message) on failure.
    """
    cfg = _smtp_config()
    if not cfg["host"] or not cfg["from_email"]:
        return False, "SMTP email service is not configured. Set SMTP_HOST, SMTP_PORT, SMTP_USERNAME, SMTP_PASSWORD, and SMTP_FROM_EMAIL."

    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"] = f"{cfg['from_name']} <{cfg['from_email']}>"
    msg["To"] = to_email

    msg.attach(MIMEText(text_body, "plain", "utf-8"))
    msg.attach(MIMEText(html_body, "html", "utf-8"))

    try:
        if cfg["port"] == 465:
            server = smtplib.SMTP_SSL(cfg["host"], cfg["port"], timeout=15)
        else:
            server = smtplib.SMTP(cfg["host"], cfg["port"], timeout=15)
            if cfg["use_tls"]:
                server.starttls()
        if cfg["username"] and cfg["password"]:
            server.login(cfg["username"], cfg["password"])
        server.sendmail(cfg["from_email"], [to_email], msg.as_string())
        server.quit()
        return True, ""
    except smtplib.SMTPAuthenticationError:
        return False, "SMTP authentication failed. Check SMTP_USERNAME and SMTP_PASSWORD (use a Gmail App Password if using Gmail)."
    except Exception as exc:
        return False, f"Email delivery failed: {str(exc)}"


def send_otp_email(to_email: str, otp_code: str, purpose: str = "login", recipient_name: str = ""):
    purpose_labels = {
        "login": ("Your GOMZI BOB PRO Login Code", "Sign-In Verification Code"),
        "signup": ("Verify Your GOMZI BOB PRO Email", "Email Verification Code"),
        "verify_email": ("Verify Your GOMZI BOB PRO Email", "Email Verification Code"),
        "reset_password": ("Reset Your GOMZI BOB PRO Password", "Password Reset Code"),
        "2fa": ("GOMZI BOB PRO Two-Factor Verification", "Two-Factor Security Code"),
    }
    subject, heading = purpose_labels.get(purpose, ("Your GOMZI BOB PRO Verification Code", "Verification Code"))
    greeting = f"Hi {escape(recipient_name)}," if recipient_name else "Hello,"
    body_html = f"""
      <h1 style="margin:0 0 12px;font-size:22px;font-weight:700;color:#202820;">{escape(heading)}</h1>
      <p style="margin:0 0 18px;font-size:14px;color:#687264;line-height:1.6;">{greeting}<br />Use the 6-digit verification code below. This code expires in <strong>5 minutes</strong> and can only be used once.</p>
      <div style="margin:24px 0;padding:18px;background-color:#F5F8EF;border:1px solid #E2E8DA;border-radius:12px;text-align:center;">
        <span style="font-size:32px;font-weight:800;letter-spacing:10px;color:#202820;font-family:'Courier New',monospace;">{escape(otp_code)}</span>
      </div>
      <p style="margin:0;font-size:13px;color:#687264;">Never share this code with anyone. GOMZI staff will never ask for your verification code.</p>
    """
    html = _render_branded_email(subject, f"Your verification code is {otp_code}", body_html)
    text = (
        f"{heading}\n\n"
        f"Your GOMZI BOB PRO verification code is: {otp_code}\n"
        f"This code expires in 5 minutes and is single-use.\n"
    )
    return send_email(to_email, subject, html, text)


def send_welcome_email(to_email: str, full_name: str):
    subject = "Welcome to GOMZI BOB PRO — AI Packaging Studio"
    body_html = f"""
      <h1 style="margin:0 0 12px;font-size:22px;font-weight:700;color:#202820;">Welcome, {escape(full_name)}!</h1>
      <p style="margin:0 0 16px;font-size:14px;color:#687264;line-height:1.6;">Your email has been verified. Your account is currently <strong>pending administrator approval</strong>. Once approved, you will receive an email confirmation and can sign in to your workspace.</p>
    """
    html = _render_branded_email(subject, "Your email is verified and awaiting approval", body_html)
    text = f"Welcome, {full_name}! Your email is verified and your account is pending administrator approval."
    return send_email(to_email, subject, html, text)


def send_password_reset_email(to_email: str, reset_url: str, full_name: str = ""):
    subject = "Reset Your GOMZI BOB PRO Password"
    body_html = f"""
      <h1 style="margin:0 0 12px;font-size:22px;font-weight:700;color:#202820;">Password Reset Request</h1>
      <p style="margin:0 0 18px;font-size:14px;color:#687264;line-height:1.6;">Hi {escape(full_name or 'there')},<br />Click the button below to reset your password. This link expires in 15 minutes.</p>
      <p style="margin:24px 0;"><a href="{escape(reset_url)}" style="display:inline-block;padding:12px 24px;background-color:#DDF3A4;color:#202820;text-decoration:none;font-weight:600;border-radius:10px;border:1px solid #CFEA8C;">Reset Password</a></p>
      <p style="margin:0;font-size:12px;color:#687264;">Or copy this link: {escape(reset_url)}</p>
    """
    html = _render_branded_email(subject, "Reset your GOMZI BOB PRO password", body_html)
    text = f"Reset your GOMZI BOB PRO password using this link (expires in 15 minutes): {reset_url}"
    return send_email(to_email, subject, html, text)


def send_account_approval_email(to_email: str, full_name: str):
    subject = "Your GOMZI BOB PRO Account Has Been Approved"
    body_html = f"""
      <h1 style="margin:0 0 12px;font-size:22px;font-weight:700;color:#202820;">Account Approved</h1>
      <p style="margin:0 0 16px;font-size:14px;color:#687264;line-height:1.6;">Hi {escape(full_name)},<br />Great news! Your GOMZI BOB PRO account has been approved by an administrator and is now <strong>Active</strong>.</p>
    """
    html = _render_branded_email(subject, "Your GOMZI BOB PRO account is now active", body_html)
    text = f"Hi {full_name}, your GOMZI BOB PRO account has been approved and is now active."
    return send_email(to_email, subject, html, text)


def send_account_rejection_email(to_email: str, full_name: str, reason: str = ""):
    subject = "Update on Your GOMZI BOB PRO Account Request"
    reason_block = f"<p style='margin:0 0 16px;font-size:14px;color:#DC4545;'>Reason: {escape(reason)}</p>" if reason else ""
    body_html = f"""
      <h1 style="margin:0 0 12px;font-size:22px;font-weight:700;color:#202820;">Account Request Declined</h1>
      <p style="margin:0 0 16px;font-size:14px;color:#687264;line-height:1.6;">Hi {escape(full_name)},<br />Unfortunately, your GOMZI BOB PRO account request was not approved at this time.</p>
      {reason_block}
    """
    html = _render_branded_email(subject, "Update on your GOMZI BOB PRO account", body_html)
    text = f"Hi {full_name}, your GOMZI BOB PRO account request was not approved. {reason}"
    return send_email(to_email, subject, html, text)


def send_new_login_alert_email(to_email: str, full_name: str, ip_address: str, user_agent: str):
    subject = "New Sign-In to Your GOMZI BOB PRO Account"
    body_html = f"""
      <h1 style="margin:0 0 12px;font-size:22px;font-weight:700;color:#202820;">New Login Detected</h1>
      <p style="margin:0 0 16px;font-size:14px;color:#687264;line-height:1.6;">Hi {escape(full_name or 'there')},<br />A new sign-in to your GOMZI BOB PRO account was detected.</p>
      <div style="padding:14px 16px;background-color:#F5F8EF;border:1px solid #E2E8DA;border-radius:10px;font-size:13px;color:#202820;">
        <strong>IP Address:</strong> {escape(ip_address)}<br />
        <strong>Device:</strong> {escape(user_agent[:120])}
      </div>
    """
    html = _render_branded_email(subject, "New sign-in detected on your account", body_html)
    text = f"New login detected on your GOMZI BOB PRO account from IP {ip_address}."
    return send_email(to_email, subject, html, text)
