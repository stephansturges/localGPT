"""Honor native per-user feature permissions on deployment-owned endpoints."""
from fastapi import HTTPException
async def require(user,feature):
 from open_webui.models.config import Config
 from open_webui.utils.access_control import has_permission
 if user.role!='admin' and not await has_permission(user.id,feature,await Config.get('user.permissions')):
  raise HTTPException(403,'This feature is disabled for your account.')
