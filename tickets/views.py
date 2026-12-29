from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST
from .forms import CommentForm, ManageForm, TicketForm
from .models import Ticket

S = Ticket.Status


def get_ticket(user, pk):
    return get_object_or_404(Ticket.objects.visible_to(user), pk=pk)


def log(ticket, user, text):
    ticket.comments.create(author=user, body=text, is_update=True)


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
    context.update(
        unassigned_count=unassigned.count(),
        tickets=unassigned[:8],
        mine=qs.filter(active, assigned_to=request.user).count(),
        high=qs.filter(active, priority=Ticket.Priority.HIGH).count(),
        team=get_user_model().objects.filter(is_staff=True, is_active=True).annotate(
            load=Count("assigned_tickets", filter=Q(assigned_tickets__status__in=[S.OPEN, S.IN_PROGRESS]))
        ).order_by("-load", "username"),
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

    form = TicketForm(request.POST or None, instance=ticket)
    if form.is_valid():
        ticket = form.save()
        if pk and form.changed_data:
            log(ticket, request.user, "Edited " + ", ".join(form.changed_data))
        messages.success(request, "Ticket saved.")
        return redirect("ticket_detail", ticket.pk)
    return render(request, "tickets/form.html", {"form": form, "editing": pk})

@login_required
def ticket_detail(request, pk):
    ticket = get_ticket(request.user, pk)
    form = CommentForm(request.POST or None)
    if request.method == "POST":
        if ticket.status == S.CLOSED:
            raise PermissionDenied
        if form.is_valid():
            form.instance.ticket, form.instance.author = ticket, request.user
            form.save()
            ticket.save(update_fields=["updated_at"])
            return redirect("ticket_detail", pk)
    return render(request, "tickets/detail.html", {
        "ticket": ticket, "form": form,
        "comments": ticket.comments.select_related("author"),
        "manage": ManageForm(instance=ticket) if request.user.is_staff else None,
    })

@login_required
@require_POST
def ticket_manage(request, pk):
    if not request.user.is_staff:
        raise PermissionDenied
    ticket = get_ticket(request.user, pk)
    form = ManageForm(request.POST, instance=ticket)
    if form.is_valid():
        form.save()
        for name in form.changed_data:
            value = getattr(ticket, f"get_{name}_display", lambda: ticket.assigned_to or "nobody")()
            log(ticket, request.user, f"Set {name.replace('_', ' ')} to {value}")
        messages.success(request, "Ticket updated.")
    else:
        messages.error(request, "Ticket not updated. Check the values and try again.")
    return redirect("ticket_detail", pk)

@login_required
@require_POST
def ticket_toggle(request, pk):
    """Close a ticket, or reopen a resolved/closed one."""
    ticket = get_ticket(request.user, pk)
    ticket.status = S.OPEN if ticket.status in (S.RESOLVED, S.CLOSED) else S.CLOSED
    ticket.save()
    log(ticket, request.user, f"Set status to {ticket.get_status_display()}")
    return redirect("ticket_detail", pk)
