# -*- coding: utf-8 -*-
from pathlib import Path
from typing import Dict, List, Optional, Tuple
from utils import print_section

def _items(result):
    """Normalize OCI pagination result to a list of model objects."""
    if result is None:
        return []
    if hasattr(result, "data"):
        data = result.data
        if isinstance(data, list):
            return data
    if isinstance(result, list):
        return result
    return []

def collect_subnet_image_manual(oci_config_path: Path) -> Tuple[str, str, Optional[str]]:
    print_section(
        "Manual subnet-id and image-id",
        "subnet-id: Networking - Virtual Cloud Networks - your VCN - Subnets - copy subnet OCID.\n\n"
        "image-id: Canonical Ubuntu 24.04 AArch64 platform image OCID (Compute - Create Instance flow).\n",
    )
    sid = input("subnet-id: ").strip()
    iid = input("image-id: ").strip()
    if not sid or not iid:
        raise ValueError("subnet-id and image-id are required.")
    launch_comp = _compartment_from_subnet(oci_config_path, sid)
    return sid, iid, launch_comp

def _compartment_from_subnet(oci_config_path, subnet_id):
    try:
        import oci
        cfg = oci.config.from_file(str(oci_config_path), "DEFAULT")
        net = oci.core.VirtualNetworkClient(cfg)
        return net.get_subnet(subnet_id).data.compartment_id
    except Exception:
        return None

def _discover_subnet_and_image(oci_config_path: Path, compartment_override=None) -> Tuple[str, str, Optional[str]]:
    subnet_ids, image_id, subnet_compartments = _discover_subnets_and_image(oci_config_path, compartment_override)
    sid = subnet_ids[0]
    return sid, image_id, subnet_compartments.get(sid)

def _discover_subnets_and_image(oci_config_path: Path, compartment_override=None) -> Tuple[List[str], str, Dict[str, Optional[str]]]:
    import oci
    from oci.pagination import list_call_get_all_results
    config = oci.config.from_file(str(oci_config_path), "DEFAULT")
    compartment = compartment_override or config.get("tenancy")
    if not compartment:
        raise RuntimeError("tenancy missing from OCI config")

    network = oci.core.VirtualNetworkClient(config)
    compute = oci.core.ComputeClient(config)
    vcns = _items(list_call_get_all_results(network.list_vcns, compartment_id=compartment))
    subnet_rows = []
    for vcn in vcns:
        if getattr(vcn, "lifecycle_state", None) not in (None, "AVAILABLE"):
            continue
        subs = _items(list_call_get_all_results(network.list_subnets, compartment_id=compartment, vcn_id=vcn.id))
        vcn_name = getattr(vcn, "display_name", None) or str(vcn.id)
        for s in subs:
            if getattr(s, "lifecycle_state", None) == "AVAILABLE":
                subnet_rows.append((s, vcn_name))

    if not subnet_rows:
        raise RuntimeError("No AVAILABLE subnets.")

    subnet_ids = [row[0].id for row in subnet_rows]
    subnet_compartments = {
        row[0].id: getattr(row[0], "compartment_id", None) for row in subnet_rows
    }

    kwargs = {"compartment_id": compartment, "operating_system": "Canonical Ubuntu", "operating_system_version": "24.04"}
    try:
        imgs = _items(list_call_get_all_results(compute.list_images, shape="VM.Standard.A1.Flex", **kwargs))
    except Exception:
        imgs = _items(list_call_get_all_results(compute.list_images, **kwargs))

    def likely_aarch64(im):
        dn = (getattr(im, "display_name", None) or "").lower()
        return "x86" not in dn and "amd64" not in dn and any(k in dn for k in ("aarch64", "arm64", "aarch", "ampere", "a1", "arm"))

    arm = [im for im in imgs if getattr(im, "lifecycle_state", None) == "AVAILABLE" and likely_aarch64(im)]
    if not arm:
        arm = [im for im in imgs if getattr(im, "lifecycle_state", None) == "AVAILABLE" and "x86" not in (getattr(im, "display_name", None) or "").lower()]

    if not arm:
        raise RuntimeError("No Ubuntu 24.04 AArch64 image found.")

    # Auto-select first available image to keep flow non-interactive.
    iid = arm[0].id

    return subnet_ids, iid, subnet_compartments

def collect_subnet_and_image(oci_config_path: Path, manual=False, compartment_override=None) -> Tuple[str, str, Optional[str]]:
    if manual:
        return collect_subnet_image_manual(oci_config_path)
    try:
        return _discover_subnet_and_image(oci_config_path, compartment_override)
    except Exception as exc:
        print(f"Discovery failed: {exc}")
        return collect_subnet_image_manual(oci_config_path)

def collect_subnets_and_image(oci_config_path: Path, compartment_override=None) -> Tuple[List[str], str, Dict[str, Optional[str]]]:
    try:
        return _discover_subnets_and_image(oci_config_path, compartment_override)
    except Exception as exc:
        print(f"Discovery failed: {exc}")
        sid, iid, launch_comp = collect_subnet_image_manual(oci_config_path)
        return [sid], iid, {sid: launch_comp}
