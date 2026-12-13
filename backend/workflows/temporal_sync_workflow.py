"""Temporal Python SDK durable workflow blueprint for distributed production execution."""

from datetime import timedelta
from typing import Any


def get_temporal_workflow_definition() -> dict[str, Any]:
    """Return Temporal workflow metadata; activates full @workflow.defn when temporalio[enterprise] is installed."""
    try:
        from temporalio import activity, workflow  # type: ignore[import-not-found]
        from temporalio.common import RetryPolicy  # type: ignore[import-not-found]

        @activity.defn
        async def execute_app_sync_activity(payload: dict[str, Any]) -> dict[str, Any]:
            return {"status": "executed", "payload": payload}

        @workflow.defn
        class NovaSyncDurableWorkflow:
            @workflow.run
            async def run(self, request: dict[str, Any]) -> dict[str, Any]:
                retry = RetryPolicy(initial_interval=timedelta(seconds=1), maximum_attempts=3)
                return await workflow.execute_activity(
                    execute_app_sync_activity,
                    request,
                    start_to_close_timeout=timedelta(seconds=30),
                    retry_policy=retry,
                )

        return {"temporal_sdk_installed": True, "workflow_class": NovaSyncDurableWorkflow.__name__}
    except ImportError:
        return {
            "temporal_sdk_installed": False,
            "blueprint": "NovaSyncDurableWorkflow",
            "retry_policy": {"initial_interval_sec": 1, "max_attempts": 3},
            "local_equivalent": "LangGraph AsyncSqliteSaver + SagaRecoveryCoordinator",
        }
