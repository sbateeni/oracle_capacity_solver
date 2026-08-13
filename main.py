# -*- coding: utf-8 -*-
import argparse
import os
import re
import sys
import time
from pathlib import Path
from typing import Optional

from utils import print_section, ensure_python_version, pip_install_packages, run
from oci_setup import ensure_oci_cli, get_oci_dir, generate_rsa_keypair, public_pem_for_oracle_api, write_oci_config
from discovery import collect_subnet_and_image

EMBEDDED_CAPACITY_PY = r'''# -*- coding: utf-8 -*-
import argparse
import os
import random
import string
import sys
import oci

def rand_suffix(n=4):
    return "".join(random.choices(string.ascii_lowercase + string.digits, k=n))

def is_capacity_error(exc: oci.exceptions.ServiceError) -> bool:
    msg = (exc.message or "").lower()
    retryable_statuses = {429, 500}
    retryable_markers = (
        "out of host capacity",
        "capacity",
        "unavailable",
        "overallocated",
        "too many requests",
        "rate limit",
        "throttle",
    )
    return exc.status in retryable_statuses or any(k in msg for k in retryable_markers)

def read_ssh_public_key():
    """Read SSH public key from common locations. Returns None if not found."""
    candidates = [
        os.path.expanduser("~/.ssh/id_rsa.pub"),
        os.path.expanduser("~/.ssh/id_ed25519.pub"),
        os.path.expanduser("~/.ssh/id_ecdsa.pub"),
    ]
    for path in candidates:
        if os.path.exists(path):
            with open(path, "r") as f:
                key = f.read().strip()
            if key:
                print(f"[SSH] Using public key: {path}", file=sys.stderr)
                return key
    print("[SSH] WARNING: No SSH public key found. You will NOT be able to SSH into the instance!", file=sys.stderr)
    print("[SSH] Generate one with: ssh-keygen -t ed25519", file=sys.stderr)
    return None

def notify_success_windows(instance_id, ad_name):
    """Play a beep and write a success log file on Windows."""
    try:
        import winsound
        for _ in range(3):  # 3 beeps
            winsound.Beep(1000, 400)
            import time; time.sleep(0.2)
    except Exception:
        pass
    try:
        log_path = os.path.join(os.path.dirname(__file__), "INSTANCE_CREATED.txt")
        import datetime
        with open(log_path, "w") as f:
            f.write(f"SUCCESS!\n")
            f.write(f"Instance ID : {instance_id}\n")
            f.write(f"AD          : {ad_name}\n")
            f.write(f"Time        : {datetime.datetime.now().isoformat()}\n")
        print(f"[SUCCESS] Instance details saved to: {log_path}", file=sys.stderr)
    except Exception as e:
        print(f"[WARNING] Could not write success log: {e}", file=sys.stderr)

def main():
    p = argparse.ArgumentParser()
    p.add_argument("--region", required=True)
    p.add_argument("--shape", required=True)
    p.add_argument("--ocpus", type=float, required=True)
    p.add_argument("--memory", type=float, required=True)
    p.add_argument("--subnet-id", dest="subnet_id", required=True)
    p.add_argument("--image-id", dest="image_id", required=True)
    p.add_argument("--compartment-id", dest="compartment_id", default=None)
    args = p.parse_args()

    config = oci.config.from_file()
    config["region"] = args.region
    compartment = args.compartment_id or config.get("tenancy")

    identity = oci.identity.IdentityClient(config)
    ads = identity.list_availability_domains(config["tenancy"]).data
    compute = oci.core.ComputeClient(config)

    name = f"a1-flex-{rand_suffix()}"
    ssh_key = read_ssh_public_key()
    metadata = {"ssh_authorized_keys": ssh_key} if ssh_key else {}

    for ad in ads:
        details = oci.core.models.LaunchInstanceDetails(
            compartment_id=compartment,
            availability_domain=ad.name,
            display_name=name,
            shape=args.shape,
            shape_config=oci.core.models.LaunchInstanceShapeConfigDetails(ocpus=args.ocpus, memory_in_gbs=args.memory),
            source_details=oci.core.models.InstanceSourceViaImageDetails(image_id=args.image_id),
            create_vnic_details=oci.core.models.CreateVnicDetails(
                subnet_id=args.subnet_id,
                assign_public_ip=True,
            ),
            metadata=metadata,
        )
        try:
            resp = compute.launch_instance(details)
            instance_id = resp.data.id
            print("SUCCESS", instance_id)
            notify_success_windows(instance_id, ad.name)
            return 0
        except oci.exceptions.ServiceError as e:
            if is_capacity_error(e):
                print(f"RETRY_AD {ad.name}: {e.status} {e.code} {e.message}", file=sys.stderr)
                continue
            print(f"FATAL {e.status} {e.code} {e.message}", file=sys.stderr)
            return 2
    print("RETRY_ALL_ADS", file=sys.stderr)
    return 1

if __name__ == "__main__":
    sys.exit(main())
'''

def deploy_embedded_capacity_tool(tool_dir: Path) -> Path:
    tool_dir.mkdir(parents=True, exist_ok=True)
    cap = tool_dir / "capacity.py"
    cap.write_text(EMBEDDED_CAPACITY_PY, encoding="utf-8")
    return cap

def run_capacity_loop(cap_script, subnet_id, image_id, retry_interval: Optional[int] = None, launch_compartment_id=None):
    def sleep_with_countdown(seconds):
        while seconds > 0:
            mins, secs = divmod(seconds, 60)
            print(f"Next retry in {mins:02d}:{secs:02d}", end="\r", flush=True)
            time.sleep(1)
            seconds -= 1
        print(" " * 40, end="\r", flush=True)

    if isinstance(subnet_id, (list, tuple)):
        subnet_ids = [s for s in subnet_id if s]
    else:
        subnet_ids = [subnet_id]
    if not subnet_ids:
        raise ValueError("At least one subnet-id is required.")

    default_compartment = None
    compartment_by_subnet = {}
    if isinstance(launch_compartment_id, dict):
        compartment_by_subnet = dict(launch_compartment_id)
    elif isinstance(launch_compartment_id, (list, tuple)):
        for sid, comp in zip(subnet_ids, launch_compartment_id):
            if comp:
                compartment_by_subnet[sid] = comp
    elif launch_compartment_id:
        default_compartment = launch_compartment_id

    attempt = 0
    while True:
        attempt += 1
        current_subnet = subnet_ids[(attempt - 1) % len(subnet_ids)]
        current_compartment = compartment_by_subnet.get(current_subnet) or default_compartment
        print(f"\n--- attempt #{attempt} | subnet {((attempt - 1) % len(subnet_ids)) + 1}/{len(subnet_ids)} ---")
        cmd = [
            sys.executable, str(cap_script),
            "--region", "il-jerusalem-1",
            "--shape", "VM.Standard.A1.Flex",
            "--ocpus", "1",
            "--memory", "6",
            "--subnet-id", current_subnet,
            "--image-id", image_id,
        ]
        if current_compartment:
            cmd.extend(["--compartment-id", current_compartment])
        p = run(cmd, capture_output=True, text=True)
        combined_output = (p.stdout or "") + (p.stderr or "")
        print(combined_output)
        if p.returncode == 0 and "SUCCESS" in p.stdout:
            return
        if not retry_interval:
            if p.returncode != 0:
                raise RuntimeError("Stopped without success.")
            return
        # Dynamic backoff: If we hit 429, increase the interval by 60s and stick to it.
        is_throttled = "TooManyRequests" in combined_output or " 429 " in combined_output
        
        if not isinstance(retry_interval, int):
            retry_interval = 600

        if is_throttled:
            retry_interval += 60
            print(f"Throttled by OCI (429). Increasing retry interval to {retry_interval}s (+1 minute)...")
            sleep_seconds = retry_interval
        else:
            sleep_seconds = retry_interval
            print(f"No capacity yet. Waiting {sleep_seconds}s before retry (Current interval: {sleep_seconds // 60}m)...")
        
        sleep_with_countdown(sleep_seconds)

def main() -> None:
    parser = argparse.ArgumentParser(description="Windows OCI setup and A1 Flex capacity waiter.")
    parser.add_argument("--retry-interval", type=int, default=None, help="Retry interval in seconds (e.g. 600 for 10 minutes)")
    parser.add_argument("--tool-base", type=str, default=str(Path.home()))
    parser.add_argument("--private-key", type=str, default=None)
    parser.add_argument("--manual-ocids", action="store_true")
    parser.add_argument("--compartment-id", type=str, default=None)
    args = parser.parse_args()

    ensure_python_version(3, 6)
    ensure_oci_cli()
    pip_install_packages("oci")

    oci_dir = get_oci_dir()
    if args.private_key:
        key_private = Path(args.private_key).expanduser().resolve()
    else:
        key_private, _ = generate_rsa_keypair(oci_dir)
    
    public_pem = public_pem_for_oracle_api(key_private)
    print_section("Public Key (Paste into OCI)", public_pem)

    import webbrowser
    print("-> جاري فتح صفحة Oracle Cloud في المتصفح تلقائياً...")
    print("-> 1. سجل الدخول لحسابك.")
    print("-> 2. اذهب إلى Profile (أعلى اليمين) ثم User Settings.")
    print("-> 3. انزل لأسفل إلى 'API Keys' واضغط 'Add API Key'.")
    print("-> 4. اختر 'Paste Public Keys' والصق المفتاح المطبوع أعلاه.")
    print("-> 5. ستظهر لك نافذة بها User OCID و Fingerprint و Tenancy OCID، انسخها هنا.\n")
    try:
        webbrowser.open("https://cloud.oracle.com/?tenant=myprofile")
    except Exception:
        pass

    user_ocid = input("User OCID: ").strip()
    fingerprint = input("Fingerprint: ").strip()
    tenancy_ocid = input("Tenancy OCID [ocid1.tenancy.oc1..aaaaaaaamnuzt3xza6lyawteu5ytgxtc7wu7nevtdonaagzradjpwoxieuua]: ").strip() or "ocid1.tenancy.oc1..aaaaaaaamnuzt3xza6lyawteu5ytgxtc7wu7nevtdonaagzradjpwoxieuua"
    region = input("Region [il-jerusalem-1]: ").strip() or "il-jerusalem-1"

    cfg_path = write_oci_config(oci_dir, key_private, user_ocid, fingerprint, tenancy_ocid, region)
    tool_dir = Path(args.tool_base).expanduser().resolve() / "oci-arm-host-capacity"
    cap = deploy_embedded_capacity_tool(tool_dir)

    subnet_id, image_id, launch_comp = collect_subnet_and_image(cfg_path, manual=args.manual_ocids, compartment_override=args.compartment_id)
    run_capacity_loop(cap, subnet_id, image_id, args.retry_interval, launch_comp)

if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit(130)
    except Exception as e:
        print("\nError:", e, file=sys.stderr)
        sys.exit(1)
