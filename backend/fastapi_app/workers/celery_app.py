"""Celery application and resilient Redis task dispatcher."""

from typing import Any

from celery import Celery

from config import Config


def resolve_broker_url() -> str:
    return (Config.CELERY_BROKER_URL or Config.REDIS_URL or "").strip()


def resolve_result_backend() -> str:
    return (Config.CELERY_RESULT_BACKEND or Config.REDIS_URL or "").strip()


celery_app = Celery("crowdshield_workers")
celery_app.conf.update(
    broker_url=resolve_broker_url() or "memory://",
    result_backend=resolve_result_backend() or "cache+memory://",
    task_always_eager=bool(Config.CELERY_TASK_ALWAYS_EAGER),
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    task_acks_late=True,
    task_reject_on_worker_lost=True,
)


class OcrTaskDispatcher:
    """Dispatches async OCR jobs to Celery/Redis or records queued_retry if broker is offline."""

    def dispatch(self, document_id: int) -> dict[str, Any]:
        from .ocr_tasks import process_document_ocr_task

        if Config.CELERY_TASK_ALWAYS_EAGER:
            celery_app.conf.task_always_eager = True
            async_res = process_document_ocr_task.delay(int(document_id))
            return {
                "dispatched": True,
                "queue_status": "eager_completed",
                "task_id": str(getattr(async_res, "id", "") or ""),
            }

        broker_url = resolve_broker_url()
        if not broker_url:
            return {
                "dispatched": False,
                "queue_status": "queued_retry",
                "task_id": None,
            }

        try:
            celery_app.conf.broker_url = broker_url
            backend_url = resolve_result_backend()
            if backend_url:
                celery_app.conf.result_backend = backend_url
            async_res = process_document_ocr_task.delay(int(document_id))
            return {
                "dispatched": True,
                "queue_status": "queued",
                "task_id": str(getattr(async_res, "id", "") or ""),
            }
        except Exception:
            # Redis temporarily offline: upload persists safely as 'pending' for retry/manual run.
            return {
                "dispatched": False,
                "queue_status": "queued_retry",
                "task_id": None,
            }
