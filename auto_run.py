# -*- coding: utf-8 -*-
import configparser
import sys
from pathlib import Path

from utils import ensure_python_version, pip_install_packages
from oci_setup import ensure_oci_cli, get_oci_dir, write_oci_config
from discovery import collect_subnets_and_image
from main import deploy_embedded_capacity_tool, run_capacity_loop

def main() -> None:
    print("="*60)
    print("OCI Auto Setup - Starting...")
    print("="*60)
    
    print("\n[1/6] Checking Python version...")
    ensure_python_version(3, 6)
    
    print("\n[2/6] Setting up OCI CLI...")
    ensure_oci_cli()
    
    print("\n[3/6] Installing OCI packages...")
    pip_install_packages("oci")
    
    print("\n[4/6] Loading OCI credentials from local config...")
    project_cfg = Path(__file__).resolve().parent / "oci_config.ini"
    if not project_cfg.exists():
        print("ERROR: Missing project config:", project_cfg)
        sys.exit(1)

    parser = configparser.ConfigParser()
    parser.read(project_cfg, encoding="utf-8")
    if "DEFAULT" not in parser:
        print("ERROR: Missing [DEFAULT] in", project_cfg)
        sys.exit(1)

    default = parser["DEFAULT"]
    user_ocid = default.get("user", "").strip()
    fingerprint = default.get("fingerprint", "").strip()
    tenancy_ocid = default.get("tenancy", "").strip()
    region = default.get("region", "").strip()

    if not all([user_ocid, fingerprint, tenancy_ocid, region]):
        print("ERROR: oci_config.ini is missing one or more required fields.")
        sys.exit(1)

    oci_dir = get_oci_dir()
    key_private = oci_dir / "oci_api_key"
    if not key_private.exists():
        print("ERROR: Private key file not found at:", key_private)
        sys.exit(1)

    print("Private key file found:", key_private)
    print("Using fingerprint:", fingerprint)

    print("Writing OCI config file...")
    cfg_path = write_oci_config(oci_dir, key_private, user_ocid, fingerprint, tenancy_ocid, region)
    print(f"OCI config written to: {cfg_path}")
    
    # Deploy capacity tool
    print("\n[5/6] Deploying capacity tool...")
    tool_dir = Path.home() / "oci-arm-host-capacity"
    cap = deploy_embedded_capacity_tool(tool_dir)
    print(f"Capacity tool deployed to: {cap}")
    
    # Get subnet and image IDs automatically.
    print("\n[6/6] Discovering subnet and image IDs...")
    subnet_ids, image_id, subnet_compartments = collect_subnets_and_image(cfg_path)
    
    print("\n" + "="*60)
    print("Configuration Complete!")
    print("="*60)
    print(f"Subnet count: {len(subnet_ids)}")
    print(f"Primary subnet: {subnet_ids[0]}")
    print(f"Image ID: {image_id}")
    print(f"\nStarting capacity waiter (retries every 180 seconds, rotating subnets)...")
    print("="*60 + "\n")
    
    # Start the capacity loop
    run_capacity_loop(
        cap,
        subnet_ids,
        image_id,
        retry_interval=180,
        launch_compartment_id=subnet_compartments,
    )

if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n\nStopped by user.")
        sys.exit(130)
    except Exception as e:
        print(f"\nError: {e}", file=sys.stderr)
        import traceback
        traceback.print_exc()
        sys.exit(1)
