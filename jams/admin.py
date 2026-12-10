from django.contrib import admin, messages
from django.db.models import Count

from .models import Comment, Criterion, Entry, Jam, Rating


class CriterionInline(admin.TabularInline):
    model = Criterion
    extra = 1


@admin.register(Jam)
class JamAdmin(admin.ModelAdmin):
    list_display = ["title", "phase_now", "starts_at", "submissions_close_at", "voting_closes_at", "entries"]
    prepopulated_fields = {"slug": ["title"]}
    search_fields = ["title", "theme"]
    inlines = [CriterionInline]

    def get_queryset(self, request):
        return super().get_queryset(request).with_entry_count()

    @admin.display(description="Phase")
    def phase_now(self, jam):
        return jam.phase()

    @admin.display(description="Entries", ordering="entry_count")
    def entries(self, jam):
        return jam.entry_count


@admin.register(Entry)
class EntryAdmin(admin.ModelAdmin):
    list_display = ["title", "jam", "author", "voters", "disqualified", "created_at"]
    list_filter = ["jam", "disqualified"]
    search_fields = ["title", "pitch", "author__username"]
    autocomplete_fields = ["author", "teammates"]
    list_select_related = ["jam", "author"]
    actions = ["disqualify", "reinstate"]

    def get_queryset(self, request):
        return super().get_queryset(request).annotate(voter_count=Count("ratings__voter", distinct=True))

    @admin.display(description="Voters", ordering="voter_count")
    def voters(self, entry):
        return entry.voter_count

    @admin.action(description="Disqualify the selected entries")
    def disqualify(self, request, queryset):
        changed = queryset.filter(disqualified=False).update(disqualified=True, disqualified_reason=f"Disqualified by {request.user.username}.")
        self.message_user(request, f"{changed} entries disqualified. They are out of the lists and the ranking; their ratings are kept.", messages.WARNING)

    @admin.action(description="Let the selected entries back in")
    def reinstate(self, request, queryset):
        changed = queryset.filter(disqualified=True).update(disqualified=False, disqualified_reason="")
        self.message_user(request, f"{changed} entries are back in.", messages.SUCCESS)


@admin.register(Rating)
class RatingAdmin(admin.ModelAdmin):
    list_display = ["entry", "criterion", "voter", "score"]
    list_filter = ["entry__jam", "criterion__name", "score"]
    search_fields = ["entry__title", "voter__username"]
    list_select_related = ["entry", "criterion", "voter"]


@admin.register(Comment)
class CommentAdmin(admin.ModelAdmin):
    list_display = ["entry", "author", "created_at", "text"]
    search_fields = ["text", "author__username", "entry__title"]
    list_select_related = ["entry", "author"]


admin.site.site_header = admin.site.site_title = "Jam Board"
