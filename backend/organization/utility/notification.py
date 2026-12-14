import re


from organization.models.organization_project_published import OrgProjectPublished
from organization.models.members import MembershipRequests
from organization.utility.email import (
    send_join_project_request_email,
    send_mention_email,
    send_org_project_published_email,
    send_project_like_email,
)
from climateconnect_api.models import UserProfile
from climateconnect_api.models.notification import (
    Notification,
    UserNotification,
)
from climateconnect_api.utility.notification import (
    create_user_notification,
    send_comment_notification,
    # send_out_live_notification,
    create_follower_notification,
)
from organization.utility.project import (
    get_common_related_hub,
    get_project_admin_creators,
)
from django.contrib.auth.models import User
from organization.models import ProjectMember
from organization.models.content import ProjectComment


def create_project_comment_reply_notification(
    project, comment, sender, user_url_slugs_to_ignore
):
    notification = send_comment_notification(
        is_reply=True,
        notification_type=Notification.REPLY_TO_PROJECT_COMMENT,
        comment=comment,
        sender=sender,
        user_url_slugs_to_ignore=user_url_slugs_to_ignore,
        comment_model=ProjectComment,
        comment_object_name="project_comment",
        object_commented_on=project,
    )

    return notification


def create_project_comment_notification(
    project, comment, sender, user_url_slugs_to_ignore
):
    notification = send_comment_notification(
        is_reply=False,
        notification_type=Notification.PROJECT_COMMENT,
        comment=comment,
        sender=sender,
        user_url_slugs_to_ignore=user_url_slugs_to_ignore,
        comment_model=ProjectComment,
        comment_object_name="project_comment",
        object_commented_on=project,
    )
    return notification


def get_mentions(text, url_slugs_only):
    r = re.compile("(@@@__(?P<url_slug>[^\^]*)\^\^__(?P<display>[^\@]*)@@@\^\^\^)")
    matches = re.findall(r, text)
    if url_slugs_only:
        return list(map((lambda m: m[1]), matches))
    return matches


def create_comment_mention_notification(entity_type, entity, comment, sender):
    if entity_type == "project":
        notification = Notification.objects.create(
            notification_type=Notification.MENTION, project_comment=comment
        )

    if entity_type == "idea":
        notification = Notification.objects.create(
            notification_type=Notification.MENTION, idea_comment=comment
        )
    matches = get_mentions(text=comment.content, url_slugs_only=False)
    sender_url_slug = UserProfile.objects.get(user=sender).url_slug

    for m in matches:
        _, url_slug, _ = m[0], m[1], m[2]
        if not url_slug == sender_url_slug:
            user = UserProfile.objects.filter(url_slug=url_slug)[0].user
            create_user_notification(user, notification)
            # send_out_live_notification(user.id)
            common_hub_url = get_common_related_hub(user, entity)
            send_mention_email(
                user=user,
                entity_type=entity_type,
                entity=entity,
                comment=comment.content,
                sender=sender,
                notification=notification,
                hub_url=common_hub_url,
            )
    return notification


def create_project_follower_notification(project_follower):
    create_follower_notification(
        notif_type_number=Notification.PROJECT_FOLLOWER,
        follower=project_follower,
        follower_entity=project_follower.project,
        follower_user_id=project_follower.user.id,
    )


def create_organization_follower_notification(organization_follower):
    create_follower_notification(
        notif_type_number=Notification.ORGANIZATION_FOLLOWER,
        follower=organization_follower,
        follower_entity=organization_follower.organization,
        follower_user_id=organization_follower.user.id,
    )


def create_organization_project_published_notification(
    followers, organization, project
):
    for follower in followers:
        org_project_published = OrgProjectPublished.objects.create(
            organization=organization, project=project, user=follower.user
        )
        notification = Notification.objects.create(
            notification_type=Notification.ORG_PROJECT_PUBLISHED,
            org_project_published=org_project_published,
        )
        create_user_notification(org_project_published.user, notification)
        common_hub_url = get_common_related_hub(follower.user, project)
        send_org_project_published_email(
            user=org_project_published.user,
            org_project_published=org_project_published,
            notification=notification,
            hub_url=common_hub_url,
        )


def create_project_join_request_notification(
    requester, project_admins, project, request
):
    """
    Creates a notification about a joining request from a requester to a project admin.
    :param requester: UserProfile object of the user who's sent the request
    :type requester: User
    :param project_admin: Iterable UserProfile object of the project administrators
    :type project_admin: List(UserProfile)

    """
    requester_name = requester.first_name + " " + requester.last_name
    notification = Notification.objects.create(
        notification_type=Notification.JOIN_PROJECT_REQUEST,
        text=f"{requester_name} wants to join your project {project.name}!",
        membership_request=request,
    )

    for project_admin in project_admins:
        create_user_notification(project_admin, notification)
        common_hub_url = get_common_related_hub(project_admin, project)
        send_join_project_request_email(
            user=project_admin,
            request=request,
            requester=requester,
            notification=notification,
            hub_url=common_hub_url,
        )

    return


def clear_project_join_request_notifications(request_id):
    """
    Removes the "wants to join your project" notifications of all admins for a
    join request, read or unread. Called once the request has been decided or
    withdrawn.
    Returns the number of deleted rows.
    """
    deleted, _ = UserNotification.objects.filter(
        notification__notification_type=Notification.JOIN_PROJECT_REQUEST,
        notification__membership_request_id=request_id,
    ).delete()
    return deleted


def create_project_join_request_approval_notification(request_id):
    """
    Creates a notification about an approved request to join a project to the requester.
    :param request_id: Id of the request of the approved MembershipRequest
    :type request_id: int
    """
    request = MembershipRequests.objects.get(id=request_id)
    notification = Notification.objects.create(
        notification_type=Notification.PROJECT_JOIN_REQUEST_APPROVED,
        membership_request=request,
    )
    create_user_notification(request.user, notification)


def create_project_join_request_rejection_notification(request_id):
    """
    Creates a notification about a rejected request to join a project to the requester.
    :param request_id: Id of the rejected MembershipRequest
    :type request_id: int
    """
    request = MembershipRequests.objects.get(id=request_id)
    notification = Notification.objects.create(
        notification_type=Notification.PROJECT_JOIN_REQUEST_REJECTED,
        membership_request=request,
    )
    create_user_notification(request.user, notification)


def create_project_join_request_outcome_admin_notification(request_id, approved):
    """
    Tells the other admins of the project that a join request was decided.
    The deciding admin (request.decided_by) and the requester are not notified.
    All recipients share one Notification; who decided is read from the request.
    :param request_id: Id of the decided MembershipRequest
    :type request_id: int
    :param approved: True if the request was approved, False if it was rejected
    :type approved: bool
    """
    request = MembershipRequests.objects.select_related("target_project").get(
        id=request_id
    )
    excluded_user_ids = {request.decided_by_id, request.user_id}
    recipients = [
        admin
        for admin in get_project_admin_creators(request.target_project)
        if admin.id not in excluded_user_ids
    ]
    if not recipients:
        return

    notification = Notification.objects.create(
        notification_type=(
            Notification.PROJECT_JOIN_REQUEST_APPROVED_ADMINS
            if approved
            else Notification.PROJECT_JOIN_REQUEST_REJECTED_ADMINS
        ),
        membership_request=request,
    )
    for admin in recipients:
        create_user_notification(admin, notification)


def create_project_join_request_withdrawn_admin_notification(request_id):
    """
    Tells the admins of the project that the requester withdrew their join request.
    In-app only, no emails. The requester is not notified.
    :param request_id: Id of the withdrawn MembershipRequest
    :type request_id: int
    """
    request = MembershipRequests.objects.select_related("target_project").get(
        id=request_id
    )
    recipients = [
        admin
        for admin in get_project_admin_creators(request.target_project)
        if admin.id != request.user_id
    ]
    if not recipients:
        return

    notification = Notification.objects.create(
        notification_type=Notification.PROJECT_JOIN_REQUEST_WITHDRAWN_ADMINS,
        membership_request=request,
    )
    for admin in recipients:
        create_user_notification(admin, notification)


def create_project_like_notification(project_like):
    notification = Notification.objects.create(
        notification_type=Notification.PROJECT_LIKE, project_like=project_like
    )
    project_team = ProjectMember.objects.filter(project=project_like.project).values(
        "user"
    )

    for member in project_team:
        if not member["user"] == project_like.user.id:
            user = User.objects.get(id=member["user"])
            common_hub_url = get_common_related_hub(user, project_like.project)
            create_user_notification(user, notification)
            send_project_like_email(user, project_like, notification, common_hub_url)
