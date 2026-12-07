from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from app.fork_services_remove_history import removal_key, removed_at
from app.models import TV, Episode, Item, MediaTypes, Season, Sources, Status
from integrations.fork_plex_watched_sync import _removed_since
from integrations.models import PlexAccount


class RemoveAllHistoryTests(TestCase):
    def setUp(self):
        patcher = patch(
            "app.providers.services.get_media_metadata",
            return_value={"max_progress": None, "related": {}, "episodes": []},
        )
        patcher.start()
        self.addCleanup(patcher.stop)
        self.user = get_user_model().objects.create_user(username="owner")
        self.other = get_user_model().objects.create_user(username="other")
        PlexAccount.objects.create(user=self.user, plex_token="t")

        def item(media_type, **extra):
            return Item.objects.get_or_create(
                media_type=media_type,
                source=Sources.TVDB.value,
                media_id="5",
                defaults={"title": "Show"},
                **extra,
            )[0]

        self.show = item(MediaTypes.TV.value)
        self.seasons = {}
        for user in (self.user, self.other):
            tv = TV.objects.create(
                user=user, item=self.show, status=Status.IN_PROGRESS.value
            )
            for number in (1, 2):
                season = Season.objects.create(
                    user=user,
                    related_tv=tv,
                    item=item(MediaTypes.SEASON.value, season_number=number),
                    status=Status.IN_PROGRESS.value,
                )
                Episode.objects.bulk_create(
                    [
                        Episode(
                            related_season=season,
                            item=item(
                                MediaTypes.EPISODE.value,
                                season_number=number,
                                episode_number=1,
                            ),
                        )
                    ]
                )
                self.seasons[user.username, number] = season

    def post(self, season):
        return self.client.post(
            reverse("media_remove_all"),
            {"media_type": "season", "instance_id": season.id},
        )

    def test_removing_one_season_card_removes_the_whole_show(self):
        self.client.force_login(self.user)
        self.assertEqual(self.post(self.seasons["owner", 2]).status_code, 302)
        self.assertFalse(TV.objects.filter(user=self.user).exists())
        self.assertFalse(Episode.objects.filter(related_season__user=self.user).exists())
        self.assertEqual(
            Episode.objects.filter(related_season__user=self.other).count(), 2
        )
        removed = removed_at(self.user)
        key = removal_key("tv", Sources.TVDB.value, "5")
        self.assertIn(key, removed)
        self.assertTrue(_removed_since(removed, self.show, {"lastViewedAt": 1}))
        self.assertFalse(
            _removed_since(removed, self.show, {"lastViewedAt": removed[key] + 60})
        )

    def test_cannot_remove_another_users_show(self):
        self.client.force_login(self.user)
        self.assertEqual(self.post(self.seasons["other", 1]).status_code, 404)
        self.assertTrue(TV.objects.filter(user=self.other).exists())
