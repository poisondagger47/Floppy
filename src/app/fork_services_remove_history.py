# FORK: one-click removal of a title and every play under it.
"""Remove a movie or a whole show from a user's tracking and watch history."""

from django.db import transaction
from django.utils import timezone

from app import cache_utils, history_cache
from app.models import TV, Episode, MediaTypes, Movie, MoviePlay
from integrations.models import PlexAccount

# PlexAccount.section_settings key, read by the full watched-state sync.
REMOVED_KEY = "fork_removed_titles"
REMOVABLE = ("movie", "tv", "season", "episode")


def removal_key(media_type, source, media_id):
    """Return the identity a removal is remembered under."""
    kind = "movie" if media_type == MediaTypes.MOVIE.value else "show"
    return f"{kind}:{source}:{media_id}"


def removed_at(user):
    """Return {removal key: unix time} for titles this user removed."""
    account = PlexAccount.objects.filter(user=user).first()
    return (account.section_settings or {}).get(REMOVED_KEY, {}) if account else {}


@transaction.atomic
def remove_title(user, item):
    """Delete the movie, or the show with all its seasons and episodes."""
    same_title = {"item__source": item.source, "item__media_id": item.media_id}
    if item.media_type == MediaTypes.MOVIE.value:
        trackers = Movie.objects.filter(user=user, **same_title)
        dates = list(trackers.values_list("end_date", flat=True))
        dates += MoviePlay.objects.filter(movie__in=trackers).values_list(
            "end_date", flat=True
        )
    else:
        trackers = TV.objects.filter(user=user, **same_title)
        dates = list(
            Episode.objects.filter(related_season__related_tv__in=trackers)
            .values_list("end_date", flat=True)
        )
    for tracker in list(trackers):
        tracker.delete()

    account = PlexAccount.objects.filter(user=user).first()
    if account:
        settings = dict(account.section_settings or {})
        removed = dict(settings.get(REMOVED_KEY, {}))
        key = removal_key(item.media_type, item.source, item.media_id)
        removed[key] = int(timezone.now().timestamp())
        settings[REMOVED_KEY] = removed
        account.section_settings = settings
        account.save(update_fields=["section_settings"])

    day_keys = sorted({history_cache.history_day_key(d) for d in dates if d})

    def refresh():
        cache_utils.clear_library_view_caches(
            user.id, media_types=("movie", "tv", "season", "episode", "anime")
        )
        if day_keys:
            history_cache.invalidate_history_days(
                user.id,
                day_keys=day_keys,
                logging_styles=("sessions", "repeats"),
                reason="remove_title",
                force=True,
            )

    transaction.on_commit(refresh)
