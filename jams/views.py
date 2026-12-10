from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import UserCreationForm
from django.db.models import Count, Prefetch
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from . import rules, scoring
from .forms import CommentForm, EntryForm, RatingForm
from .models import Comment, Entry, Jam, Rating

PHASE_TITLES = {Jam.RUNNING: "Running now", Jam.VOTING: "Voting now", Jam.UPCOMING: "Coming up", Jam.FINISHED: "Finished"}


def home(request):
    jams = list(Jam.objects.with_entry_count())
    groups = [(PHASE_TITLES[phase], [jam for jam in jams if jam.phase() == phase]) for phase in (Jam.RUNNING, Jam.VOTING, Jam.UPCOMING, Jam.FINISHED)]
    return render(request, "jams/home.html", {"groups": [(title, found) for title, found in groups if found]})


def jam_detail(request, slug):
    jam = get_object_or_404(Jam.objects.with_entry_count(), slug=slug)
    phase = jam.phase()
    context = {"jam": jam, "phase": phase, "criteria": list(jam.criteria.all()), "may_submit": rules.may_submit(request.user, jam)[0]}
    if request.user.is_authenticated:
        context["my_entry"] = Entry.objects.filter(jam=jam, author=request.user).first()
    if phase == Jam.FINISHED:
        context["rows"] = scoring.results(jam)
    elif phase == Jam.VOTING:
        if request.user.is_authenticated:
            context["rated"] = set(Rating.objects.filter(entry__jam=jam, voter=request.user).values_list("entry_id", flat=True))
        context["entries"] = scoring.rating_queue(jam, request.user, context.get("rated", frozenset()))
    elif phase == Jam.RUNNING:
        context["entries"] = jam.entries.filter(disqualified=False).select_related("author")
    return render(request, "jams/jam.html", context)


def entry_detail(request, slug, pk):
    entry = get_object_or_404(Entry.objects.select_related("jam", "author").prefetch_related("teammates", Prefetch("comments", Comment.objects.select_related("author"))),
                              pk=pk, jam__slug=slug)
    if entry.jam.phase() == Jam.UPCOMING:
        raise Http404
    can_rate, why_not = rules.may_rate(request.user, entry)
    context = {"entry": entry, "jam": entry.jam, "phase": entry.jam.phase(), "can_rate": can_rate, "why_not": why_not,
               "can_comment": rules.may_comment(request.user, entry)[0], "comment_form": CommentForm(), "is_mine": entry.made_by(request.user)}
    if can_rate:
        context["rating_form"] = RatingForm(entry=entry, voter=request.user)
    if entry.jam.phase() == Jam.FINISHED and not entry.disqualified:
        context["row"] = next((row for row in scoring.results(entry.jam) if row.entry.pk == entry.pk), None)
        context["criteria"] = list(entry.jam.criteria.all())
    return render(request, "jams/entry.html", context)


@login_required
def entry_edit(request, slug):
    """Hand in a game, or change the one already handed in: one entry per person and jam."""
    jam = get_object_or_404(Jam, slug=slug)
    allowed, why_not = rules.may_submit(request.user, jam)
    if not allowed:
        messages.error(request, why_not)
        return redirect(jam)
    entry = Entry.objects.filter(jam=jam, author=request.user).first()
    form = EntryForm(request.POST or None, instance=entry, author=request.user, jam=jam)
    if request.method == "POST" and form.is_valid():
        saved = form.save()
        messages.success(request, "Your game is in. You can change it until entries close.")
        return redirect(saved)
    return render(request, "jams/entry_form.html", {"jam": jam, "form": form, "entry": entry})


@login_required
@require_POST
def rate(request, slug, pk):
    entry = get_object_or_404(Entry.objects.select_related("jam").prefetch_related("teammates"), pk=pk, jam__slug=slug)
    allowed, why_not = rules.may_rate(request.user, entry)
    if not allowed:
        messages.error(request, why_not)
        return redirect(entry)
    form = RatingForm(request.POST, entry=entry, voter=request.user)
    if form.is_valid():
        form.save()
        messages.success(request, "Rating saved. You can change it until voting closes.")
    else:
        messages.error(request, "Give a score from 1 to 5 for every criterion.")
    return redirect(entry)


@login_required
@require_POST
def comment(request, slug, pk):
    entry = get_object_or_404(Entry.objects.select_related("jam"), pk=pk, jam__slug=slug)
    allowed, why_not = rules.may_comment(request.user, entry)
    form = CommentForm(request.POST)
    if not allowed:
        messages.error(request, why_not)
    elif form.is_valid():
        Comment.objects.create(entry=entry, author=request.user, text=form.cleaned_data["text"])
        messages.success(request, "Feedback posted.")
    else:
        messages.error(request, "Write something first (1000 letters at most).")
    return redirect(entry)


def signup(request):
    form = UserCreationForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        login(request, form.save())
        messages.success(request, "Welcome. Pick a jam and make something.")
        return redirect("home")
    return render(request, "registration/signup.html", {"form": form})


@login_required
def me(request):
    entries = Entry.objects.filter(author=request.user).select_related("jam") | Entry.objects.filter(teammates=request.user).select_related("jam")
    voting = []
    for jam in Jam.objects.in_phase(Jam.VOTING).annotate(total=Count("entries", distinct=True)):
        others = [entry for entry in jam.entries.filter(disqualified=False).prefetch_related("teammates") if not entry.made_by(request.user)]
        rated = Rating.objects.filter(entry__in=others, voter=request.user).values("entry").distinct().count()
        voting.append({"jam": jam, "rated": rated, "of": len(others), "percent": round(100 * rated / len(others)) if others else 0})
    return render(request, "jams/me.html", {"entries": entries.distinct(), "voting": voting})
