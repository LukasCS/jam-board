from django import forms
from django.contrib.auth import get_user_model
from django.db import transaction

from .models import Comment, Entry, Rating

FIELD = "pxl-input w-full"


class EntryForm(forms.ModelForm):
    teammate_names = forms.CharField(required=False, label="Teammates", help_text="User names, separated by commas. Teammates cannot rate this game either.",
                                     widget=forms.TextInput(attrs={"class": FIELD}))

    class Meta:
        model = Entry
        fields = ["title", "pitch", "description", "play_url"]
        widgets = {"title": forms.TextInput(attrs={"class": FIELD}), "pitch": forms.TextInput(attrs={"class": FIELD}),
                   "description": forms.Textarea(attrs={"class": "pxl-textarea w-full", "rows": 6}), "play_url": forms.URLInput(attrs={"class": FIELD})}

    def __init__(self, *args, author, jam, **kwargs):
        super().__init__(*args, **kwargs)
        self.author, self.jam = author, jam
        if self.instance.pk:
            self.fields["teammate_names"].initial = ", ".join(mate.username for mate in self.instance.teammates.all())

    def clean_teammate_names(self):
        names = [name.strip() for name in self.cleaned_data["teammate_names"].split(",") if name.strip()]
        mates = list(get_user_model().objects.filter(username__in=names))
        unknown = sorted(set(names) - {mate.username for mate in mates})
        if unknown:
            raise forms.ValidationError(f"No such user: {', '.join(unknown)}.")
        if any(mate.pk == self.author.pk for mate in mates):
            raise forms.ValidationError("You are the author already; list only the others.")
        return mates

    def save(self, commit=True):
        self.instance.author, self.instance.jam = self.author, self.jam
        with transaction.atomic():
            entry = super().save()
            entry.teammates.set(self.cleaned_data["teammate_names"])
        return entry


class RatingForm(forms.Form):
    """One row of 1 to 5 per criterion of the jam. Saving twice changes the scores; it never adds a second vote."""

    def __init__(self, *args, entry, voter, **kwargs):
        super().__init__(*args, **kwargs)
        self.entry, self.voter = entry, voter
        self.criteria = list(entry.jam.criteria.all())
        given = {rating.criterion_id: rating.score for rating in Rating.objects.filter(entry=entry, voter=voter)} if voter.is_authenticated else {}
        for criterion in self.criteria:
            self.fields[f"criterion_{criterion.pk}"] = forms.TypedChoiceField(
                label=criterion.name, choices=[(n, str(n)) for n in range(1, 6)], coerce=int, initial=given.get(criterion.pk),
                widget=forms.RadioSelect(attrs={"class": "pxl-radio"}))
        self.already_rated = bool(given)

    def save(self):
        with transaction.atomic():
            for criterion in self.criteria:
                Rating.objects.update_or_create(entry=self.entry, voter=self.voter, criterion=criterion, defaults={"score": self.cleaned_data[f"criterion_{criterion.pk}"]})


class CommentForm(forms.ModelForm):
    class Meta:
        model = Comment
        fields = ["text"]
        labels = {"text": "Your feedback"}
        widgets = {"text": forms.Textarea(attrs={"class": "pxl-textarea w-full", "rows": 3, "maxlength": 1000})}
