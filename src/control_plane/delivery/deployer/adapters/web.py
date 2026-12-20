# @arch-rel: REL-DEPLOYER-DATAPLATFORM-06
# @arch-rel: REL-DEPLOYER-DEPLOYER-07
"""Web interface adapter backed by Supabase Storage buckets/manifests.

# @arch-id: SYS-CONTROL-PLANE.CNT-DEPLOYER.CMP-WEBADAPTER
# @arch-rel: REL-DEPLOYER-DATAPLATFORM-06, REL-DEPLOYER-DEPLOYER-07
"""
from __future__ import annotations

from typing import Any, Mapping

from ..planner import desired_web_interface_state
from .storage import SupabaseBucketAdapter


class WebInterfaceAdapter(SupabaseBucketAdapter):
    adapter_name = "supabase_web"

    def desired_state(self, asset: Mapping[str, Any]) -> dict[str, Any]:
        return desired_web_interface_state(asset)
