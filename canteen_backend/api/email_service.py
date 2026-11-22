import logging
from django.conf import settings
from django.core.mail import send_mail
from django.utils import timezone

logger = logging.getLogger(__name__)


def _send_system_email(recipient_email, subject, text_message, html_message=None):
    """
    Safely sends an email alert.
    Catches and logs any transport errors so user workflows are never blocked.
    """
    if not recipient_email or '@' not in recipient_email:
        logger.warning(f"Cannot send email: invalid or empty recipient address '{recipient_email}'")
        return False

    from_email = getattr(settings, 'DEFAULT_FROM_EMAIL', 'VDart Cafe <noreply@vdart.com>')
    try:
        send_mail(
            subject=subject,
            message=text_message,
            from_email=from_email,
            recipient_list=[recipient_email],
            html_message=html_message,
            fail_silently=False,
        )
        logger.info(f"Email alert sent successfully to {recipient_email}: '{subject}'")
        return True
    except Exception as exc:
        logger.error(f"Failed to send email alert to {recipient_email}: {exc}", exc_info=True)
        return False


def send_password_reset_link_email(user, reset_url):
    """
    Sends secure, time-limited password reset link to user's registered email.
    """
    if not getattr(user, 'email', None):
        return False

    name = user.get_full_name() or user.username
    subject = "[VDart Cafe] Your Secure Password Reset Link"
    text = (
        f"Hello {name},\n\n"
        f"You have requested to reset your password for your VDart Cafe account ({user.username}).\n\n"
        f"Please click the link below (or paste it into your browser) to set your new password:\n"
        f"{reset_url}\n\n"
        f"SECURITY NOTICE: This link is time-limited and can only be used once. "
        f"After you set your new password, this link and the one-time reset permission will automatically expire.\n\n"
        f"If you did not make this request, please contact the canteen administrator immediately.\n\n"
        f"Best regards,\n"
        f"VDart Cafe Security Team"
    )
    return _send_system_email(user.email, subject, text)


def send_password_reset_request_email(user, reason=''):
    """
    Alerts the user that their password reset request has been received and queued for admin review.
    """
    if not getattr(user, 'email', None):
        return False

    name = user.get_full_name() or user.username
    subject = "[VDart Cafe] Password Reset Request Received"
    text = (
        f"Hello {name},\n\n"
        f"We have received a password reset request for your VDart Cafe account ({user.username}).\n"
        f"Your request is currently pending administrator review and approval.\n\n"
        f"Reason provided: {reason or 'None provided'}\n\n"
        f"Once an administrator approves your request, you will receive an alert with instructions to sign in.\n\n"
        f"If you did not submit this request, please contact your cafeteria administrator immediately.\n\n"
        f"Best regards,\n"
        f"VDart Cafe Administration Team"
    )
    return _send_system_email(user.email, subject, text)


def send_password_reset_approved_email(user, default_pwd=None):
    """
    Alerts the user that their password reset request was approved by the administrator.
    """
    if not getattr(user, 'email', None):
        return False

    name = user.get_full_name() or user.username
    subject = "[VDart Cafe] Password Reset Request Approved"
    text = (
        f"Hello {name},\n\n"
        f"Your password reset request for VDart Cafe ({user.username}) has been APPROVED by the administrator.\n\n"
        f"Your password has been reset to your default Employee ID"
        + (f" ({default_pwd}).\n\n" if default_pwd else ".\n\n")
        + f"You may now sign in using your Employee ID and set a new personal password when prompted.\n\n"
        f"Sign in here: https://vcafe.netlify.app/login\n\n"
        f"Best regards,\n"
        f"VDart Cafe Administration Team"
    )
    return _send_system_email(user.email, subject, text)


def send_password_reset_rejected_email(user, notes=''):
    """
    Alerts the user if their password reset request was declined.
    """
    if not getattr(user, 'email', None):
        return False

    name = user.get_full_name() or user.username
    subject = "[VDart Cafe] Password Reset Request Update"
    text = (
        f"Hello {name},\n\n"
        f"Your password reset request for VDart Cafe ({user.username}) was reviewed and declined.\n"
        + (f"Notes from administrator: {notes}\n\n" if notes else "\n")
        + f"If you require further assistance, please contact your office canteen administrator.\n\n"
        f"Best regards,\n"
        f"VDart Cafe Administration Team"
    )
    return _send_system_email(user.email, subject, text)


def send_password_reset_completed_email(user, ip_address=None):
    """
    Security alert sent when the user successfully finishes setting/changing their password.
    """
    if not getattr(user, 'email', None):
        return False

    name = user.get_full_name() or user.username
    time_str = timezone.now().strftime('%Y-%m-%d %H:%M:%S UTC')
    subject = "[VDart Cafe] Security Alert: Password Updated"
    text = (
        f"Hello {name},\n\n"
        f"This is an automated confirmation that the password for your VDart Cafe account ({user.username}) "
        f"was successfully changed on {time_str}"
        + (f" from IP address {ip_address}.\n\n" if ip_address else ".\n\n")
        + f"If you made this change, no further action is required.\n\n"
        f"SECURITY NOTICE: If you did NOT perform or authorize this password update, please contact the "
        f"canteen administrator immediately to secure your account.\n\n"
        f"Best regards,\n"
        f"VDart Cafe Security Team"
    )
    return _send_system_email(user.email, subject, text)


def send_admin_password_reset_email(user, default_pwd=None, admin_user=None):
    """
    Alerts the user when an administrator manually resets their password from the admin panel.
    """
    if not getattr(user, 'email', None):
        return False

    name = user.get_full_name() or user.username
    admin_name = admin_user.username if admin_user else "an administrator"
    subject = "[VDart Cafe] Administrator Reset Your Password"
    text = (
        f"Hello {name},\n\n"
        f"Your VDart Cafe account password was reset by {admin_name}.\n\n"
        f"Your password has been reset to your default Employee ID"
        + (f" ({default_pwd}).\n\n" if default_pwd else ".\n\n")
        + f"Please sign in with your default Employee ID and create your new password.\n\n"
        f"Sign in: https://vcafe.netlify.app/login\n\n"
        f"Best regards,\n"
        f"VDart Cafe Administration Team"
    )
    return _send_system_email(user.email, subject, text)

