from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import FileResponse, Http404
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.utils import timezone
from datetime import timedelta
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST
from .forms import CommentForm, ManageForm, StaffCommentForm, TicketForm
from .models import Attachment, Ticket
from .notifications import send_notification_email

S = Ticket.Status


def format_resolution(seconds):
    if not seconds:
        return "N/A"
    minutes = int(seconds // 60)
    if minutes < 60:
        return "<1h" if minutes == 0 else f"{minutes}m"
    hours = minutes // 60
    if hours < 24:
        return f"{hours}h"
    days = hours // 24
    remaining_hours = hours % 24
    return f"{days}d {remaining_hours}h" if remaining_hours else f"{days}d"


def get_ticket(user, pk):
    return get_object_or_404(Ticket.objects.visible_to(user), pk=pk)


def log(ticket, user, text):
    ticket.comments.create(author=user, body=text, is_update=True)


def auto_assign_ticket(ticket):
    active_statuses = [S.OPEN, S.IN_PROGRESS]
    if ticket.department_id:
        agents = list(ticket.department.staff_members.filter(is_staff=True, is_active=True))
    else:
        agents = list(get_user_model().objects.filter(is_staff=True, is_active=True))
    if not agents:
        return None

    workloads = {
        agent.pk: Ticket.objects.filter(assigned_to=agent, status__in=active_statuses).count()
        for agent in agents
    }
    agent = min(agents, key=lambda item: (workloads[item.pk], item.username.lower(), item.pk))
    ticket.assigned_to = agent
    ticket.save(update_fields=["assigned_to", "updated_at"])
    log(ticket, agent, f"Automatically assigned to {agent.get_username()} based on department and lowest active workload.")
    return agent


@login_required
def dashboard(request):
    qs = Ticket.objects.visible_to(request.user).select_related("created_by", "assigned_to")
    counts = dict(qs.order_by().values_list("status").annotate(Count("id")))
    context = {
        "stats": [(value, label, counts.get(value, 0)) for value, label in S.choices],
        "total": sum(counts.values()),
    }
    if not request.user.is_staff:
        context["tickets"] = qs[:8]
        return render(request, "tickets/dashboard_customer.html", context)

    active = Q(status__in=[S.OPEN, S.IN_PROGRESS])
    unassigned = qs.filter(active, assigned_to=None).order_by("-priority", "created_at")
    priority_counts = dict(qs.order_by().values_list("priority").annotate(Count("id")))
    priority_stats = [
        (Ticket.Priority.LOW, "Low", priority_counts.get(Ticket.Priority.LOW, 0)),
        (Ticket.Priority.MEDIUM, "Medium", priority_counts.get(Ticket.Priority.MEDIUM, 0)),
        (Ticket.Priority.HIGH, "High", priority_counts.get(Ticket.Priority.HIGH, 0)),
    ]
    priority_max = max((count for _, _, count in priority_stats), default=0)

    resolved_tickets = qs.filter(resolved_at__isnull=False)
    resolution_seconds = [
        (resolved_at - created_at).total_seconds()
        for created_at, resolved_at in resolved_tickets.values_list("created_at", "resolved_at")
        if resolved_at >= created_at
    ]
    average_resolution = (
        sum(resolution_seconds) / len(resolution_seconds) if resolution_seconds else 0
    )

    today = timezone.localdate()
    daily = []
    for offset in range(13, -1, -1):
        day = today - timedelta(days=offset)
        count = sum(
            1 for created_at in qs.values_list("created_at", flat=True)
            if timezone.localtime(created_at).date() == day
        )
        daily.append({"label": day.strftime("%d %b"), "count": count})
    daily_max = max((item["count"] for item in daily), default=0)
    for item in daily:
        item["width"] = round(item["count"] * 100 / daily_max) if daily_max else 0

    weekly = []
    for offset in range(7, -1, -1):
        week_start = today - timedelta(days=today.weekday()) - timedelta(weeks=offset)
        week_end = week_start + timedelta(days=6)
        count = sum(
            1 for created_at in qs.values_list("created_at", flat=True)
            if week_start <= timezone.localtime(created_at).date() <= week_end
        )
        weekly.append({
            "label": week_start.strftime("%d %b"),
            "count": count,
        })
    weekly_max = max((item["count"] for item in weekly), default=0)
    for item in weekly:
        item["width"] = round(item["count"] * 100 / weekly_max) if weekly_max else 0

    team = []
    for member in get_user_model().objects.filter(is_staff=True, is_active=True).order_by("username"):
        member_tickets = qs.filter(assigned_to=member)
        resolved = member_tickets.filter(resolved_at__isnull=False)
        durations = [
            (resolved_at - created_at).total_seconds()
            for created_at, resolved_at in resolved.values_list("created_at", "resolved_at")
            if resolved_at >= created_at
        ]
        team.append({
            "username": member.username,
            "active": member_tickets.filter(status__in=[S.OPEN, S.IN_PROGRESS]).count(),
            "resolved": resolved.count(),
            "average": format_resolution(sum(durations) / len(durations) if durations else 0),
        })

    context.update(
        unassigned_count=unassigned.count(),
        tickets=unassigned[:8],
        mine=qs.filter(active, assigned_to=request.user).count(),
        high=qs.filter(active, priority=Ticket.Priority.HIGH).count(),
        priority_stats=priority_stats,
        priority_max=priority_max,
        average_resolution=format_resolution(average_resolution),
        resolved_count=resolved_tickets.count(),
        daily_trends=daily,
        weekly_trends=weekly,
        team=team,
    )
    return render(request, "tickets/dashboard_admin.html", context)

@login_required
def ticket_list(request):
    qs = Ticket.objects.visible_to(request.user).select_related("assigned_to")
    q, status, priority = (request.GET.get(k, "").strip() for k in ("q", "status", "priority"))
    if q:
        qs = qs.filter(Q(title__icontains=q) | Q(description__icontains=q))
    if status in S.values:
        qs = qs.filter(status=status)
    if priority in ("1", "2", "3"):
        qs = qs.filter(priority=priority)
    if request.user.is_staff and request.GET.get("mine"):
        qs = qs.filter(assigned_to=request.user)
    params = request.GET.copy()
    params.pop("page", None)
    return render(request, "tickets/list.html", {
        "tickets": Paginator(qs, 15).get_page(request.GET.get("page")),
        "statuses": S.choices, "priorities": Ticket.Priority.choices,
        "q": q, "status": status, "priority": priority, "params": params.urlencode(),
    })

@login_required
def ticket_edit(request, pk=None):
    if pk:
        ticket = get_ticket(request.user, pk)
    else:
        ticket = Ticket(created_by=request.user)

    if pk and not request.user.is_staff and ticket.status != S.OPEN:
        raise PermissionDenied

    form = TicketForm(request.POST or None, request.FILES or None, instance=ticket)
    if form.is_valid():
        ticket = form.save()
        if ticket.assigned_to_id is None:
            auto_assign_ticket(ticket)
        uploaded_files = request.FILES.getlist("files")
        for uploaded in uploaded_files:
            Attachment.objects.create(
                ticket=ticket,
                uploaded_by=request.user,
                file=uploaded,
                original_name=uploaded.name,
                content_type=getattr(uploaded, "content_type", ""),
                size=uploaded.size,
            )
        if pk and form.changed_data:
            log(ticket, request.user, "Edited " + ", ".join(form.changed_data))
        messages.success(request, "Ticket saved.")
        return redirect("ticket_detail", ticket.pk)
    return render(request, "tickets/form.html", {"form": form, "editing": pk})

@login_required
def ticket_detail(request, pk):
    ticket = get_ticket(request.user, pk)
    form_class = StaffCommentForm if request.user.is_staff else CommentForm
    form = form_class(request.POST or None, request.FILES or None)
    if request.method == "POST":
        if ticket.status == S.CLOSED:
            raise PermissionDenied
        if form.is_valid():
            form.instance.ticket, form.instance.author = ticket, request.user
            comment = form.save()
            for uploaded in request.FILES.getlist("files"):
                Attachment.objects.create(
                    comment=comment,
                    ticket=ticket,
                    uploaded_by=request.user,
                    file=uploaded,
                    original_name=uploaded.name,
                    content_type=getattr(uploaded, "content_type", ""),
                    size=uploaded.size,
                )
            ticket.save(update_fields=["updated_at"])
            if request.user.is_staff and not comment.is_internal and not ticket.created_by.is_staff:
                send_notification_email(
                    request,
                    ticket.created_by,
                    ticket,
                    f"New reply on ticket #{ticket.pk}",
                    f"{request.user.get_username()} replied to your ticket:\n\n{comment.body}",
                )
            return redirect("ticket_detail", pk)
    comments = ticket.comments.select_related("author").prefetch_related("attachments")
    if not request.user.is_staff:
        comments = comments.filter(is_internal=False)
    return render(request, "tickets/detail.html", {
        "ticket": ticket, "form": form,
        "comments": comments,
        "manage": ManageForm(instance=ticket) if request.user.is_staff else None,
    })


@login_required
def attachment_download(request, pk):
    attachment = get_object_or_404(Attachment.objects.select_related("ticket", "comment"), pk=pk)
    ticket = attachment.ticket or getattr(attachment.comment, "ticket", None)
    if ticket is None:
        raise Http404
    get_ticket(request.user, ticket.pk)
    if attachment.comment and attachment.comment.is_internal and not request.user.is_staff:
        raise PermissionDenied
    if not attachment.file:
        raise Http404
    return FileResponse(
        attachment.file.open("rb"),
        as_attachment=True,
        filename=attachment.original_name,
        content_type=attachment.content_type or "application/octet-stream",
    )


@login_required
@require_POST
def ticket_manage(request, pk):
    if not request.user.is_staff:
        raise PermissionDenied
    ticket = get_ticket(request.user, pk)
    old_status = ticket.status
    old_priority = ticket.priority
    old_assigned_to = ticket.assigned_to
    old_department = ticket.department
    form = ManageForm(request.POST, instance=ticket)
    if form.is_valid():
        form.save()
        reassignment_reason = form.cleaned_data.get("reassignment_reason", "").strip()
        if (
            ticket.department_id
            and ticket.department_id != getattr(old_department, "pk", None)
            and (
                ticket.assigned_to_id is None
                or not ticket.department.staff_members.filter(pk=ticket.assigned_to_id).exists()
            )
        ):
            auto_assign_ticket(ticket)
        if ticket.status != old_status:
            log(ticket, request.user, f"Status changed from {dict(S.choices).get(old_status)} to {ticket.get_status_display()}")
        if ticket.priority != old_priority:
            log(ticket, request.user, f"Priority changed from {Ticket.Priority(old_priority).label} to {ticket.get_priority_display()}")
        if ticket.department_id != getattr(old_department, "pk", None):
            old_name = old_department.name if old_department else "none"
            log(ticket, request.user, f"Department changed from {old_name} to {ticket.department.name if ticket.department else 'none'}")
        if ticket.assigned_to_id != getattr(old_assigned_to, "pk", None):
            old_name = old_assigned_to.get_username() if old_assigned_to else "nobody"
            new_name = ticket.assigned_to.get_username() if ticket.assigned_to else "nobody"
            reason = f" Reason: {reassignment_reason}" if reassignment_reason else ""
            log(ticket, request.user, f"Assignment changed from {old_name} to {new_name}.{reason}")
            if ticket.assigned_to:
                send_notification_email(
                    request,
                    ticket.assigned_to,
                    ticket,
                    f"Ticket assigned to you: #{ticket.pk}",
                    f"Ticket #{ticket.pk}, {ticket.title}, was assigned to you.",
                )
        messages.success(request, "Ticket updated.")
    else:
        messages.error(request, "Ticket not updated. Check the values and try again.")
    return redirect("ticket_detail", pk)

@login_required
@require_POST
def ticket_toggle(request, pk):
    """Close a ticket, or reopen a resolved/closed one."""
    ticket = get_ticket(request.user, pk)
    old_status = ticket.status
    old_status_label = ticket.get_status_display()
    ticket.status = S.OPEN if ticket.status in (S.RESOLVED, S.CLOSED) else S.CLOSED
    ticket.save()
    log(ticket, request.user, f"Status changed from {old_status_label} to {ticket.get_status_display()}")
    return redirect("ticket_detail", pk)


@login_required
@require_POST
def ticket_auto_assign(request, pk):
    if not request.user.is_staff:
        raise PermissionDenied
    ticket = get_ticket(request.user, pk)
    if ticket.status in (S.RESOLVED, S.CLOSED):
        messages.error(request, "Resolved or closed tickets cannot be reassigned.")
        return redirect("ticket_detail", pk)
    agent = auto_assign_ticket(ticket)
    if agent:
        messages.success(request, f"Automatically assigned to {agent.get_username()}.")
    else:
        messages.error(request, "No active support agents are available.")
    return redirect("ticket_detail", pk)
