# Test server only (manage.py shell): bridge bot (realm admin, may create users) and a human organization OWNER, the
# provisioner (AGORA_ZULIP_ADMIN_*), for the endpoints Zulip refuses to bots and for the realm safety settings
# (invite_required, who may invite/create channels: Zulip lets only owners change some of them; bridge/realm_policy.py).
# Idempotent: creates the provisioner as owner, or promotes an existing admin. Prints KEY=value lines for bootstrap.sh.
import os

from zerver.actions.create_user import do_create_user
from zerver.actions.users import do_change_can_create_users, do_change_user_role
from zerver.models import UserProfile
from zerver.models.realms import get_realm

domain = os.environ["AGORA_DOMAIN"]
realm = get_realm("")
owner = UserProfile.objects.get(realm=realm, delivery_email=f"chat-owner@{domain}")
bot_email = f"agora-bridge-bot@{domain}"
bot = UserProfile.objects.filter(realm=realm, delivery_email=bot_email).first()
if bot is None:
    bot = do_create_user(bot_email, None, realm, "Agora", bot_type=UserProfile.DEFAULT_BOT, bot_owner=owner,
                         acting_user=owner)
if bot.role != UserProfile.ROLE_REALM_ADMINISTRATOR:
    do_change_user_role(bot, UserProfile.ROLE_REALM_ADMINISTRATOR, acting_user=owner, notify=False)
if not bot.can_create_users:
    do_change_can_create_users(bot, True)
admin_email = f"chat-provisioner@{domain}"
admin = UserProfile.objects.filter(realm=realm, delivery_email=admin_email).first()
if admin is None:
    admin = do_create_user(admin_email, None, realm, "Agora Provisioner",
                           role=UserProfile.ROLE_REALM_OWNER, acting_user=owner)
if admin.role != UserProfile.ROLE_REALM_OWNER:
    do_change_user_role(admin, UserProfile.ROLE_REALM_OWNER, acting_user=owner, notify=False)
print(f"ZULIP_BOT_EMAIL={bot.delivery_email}")
print(f"ZULIP_BOT_API_KEY={bot.api_key}")
print(f"AGORA_ZULIP_ADMIN_EMAIL={admin.delivery_email}")
print(f"AGORA_ZULIP_ADMIN_API_KEY={admin.api_key}")
