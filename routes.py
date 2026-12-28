from fastapi import APIRouter

router = APIRouter()

from routes_post import router as post_router
from routes_get import router as get_router
from routes_put import router as put_router
from routes_delete import router as delete_router
from routes_chat import router as chat_router
from routes_mail import router as mail_router
from routes_hr import router as hr_router
from routes_hr_staffing import router as hr_staffing_router
from routes_hr_roadmaps import router as hr_roadmaps_router
from routes_organization import router as organization_router
from routes_voice_agent import router as voice_agent_router

router.include_router(post_router)
router.include_router(get_router)
router.include_router(put_router)
router.include_router(delete_router)

router.include_router(chat_router)
router.include_router(mail_router)
router.include_router(hr_router)
router.include_router(hr_staffing_router)
router.include_router(hr_roadmaps_router)
router.include_router(organization_router)
router.include_router(voice_agent_router)
