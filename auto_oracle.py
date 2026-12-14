"""Oracle Mumbai A1: bounded retries, launch, notify on RUNNING, and signal stop.

Credentials are supplied exclusively as GitHub Actions secrets. This script
never relies on the viewer's browser/PC remaining online.
"""
import atexit
import base64
from email.message import EmailMessage
import os
from pathlib import Path
import smtplib
import sys
import tempfile
import time
import urllib.parse
import urllib.request

import oci


INSTANCE_NAME = os.environ.get("OCI_INSTANCE_NAME", "mmec-oracle-a1")
REGION = os.environ.get("OCI_REGION", "ap-mumbai-1")
CLOUD_INIT_FILE = Path(__file__).with_name("cloud-init-n8n.yml")


def need(name):
    value = os.environ.get(name, "").strip()
    if not value:
        raise ValueError(f"Required Actions secret is missing: {name}")
    return value


def output(name, value):
    path = os.environ.get("GITHUB_OUTPUT")
    if path:
        with open(path, "a", encoding="utf-8") as file:
            file.write(f"{name}={value}\n")


def telegram(message):
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    chat = os.environ.get("TELEGRAM_CHAT_ID")
    if not (token and chat):
        return
    data = urllib.parse.urlencode({"chat_id": chat, "text": message}).encode()
    try:
        req = urllib.request.Request(
            f"https://api.telegram.org/bot{token}/sendMessage", data=data,
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=15) as response:
            response.read()
    except Exception as exc:
        print(f"Optional Telegram notification failed: {type(exc).__name__}")


def client():
    # The signing key may be multiline or contain escaped newlines.
    private_key = need("OCI_PRIVATE_KEY").replace("\\n", "\n").rstrip() + "\n"
    handle, path = tempfile.mkstemp(prefix="oci-signing-", suffix=".pem")
    os.chmod(path, 0o600)
    with os.fdopen(handle, "w", encoding="utf-8") as file:
        file.write(private_key)
    atexit.register(lambda: os.path.isfile(path) and os.remove(path))
    config = {
        "user": need("OCI_USER_OCID"),
        "fingerprint": need("OCI_FINGERPRINT"),
        "tenancy": need("OCI_TENANCY_OCID"),
        "region": REGION,
        "key_file": path,
    }
    oci.config.validate_config(config)
    return oci.core.ComputeClient(config)


def list_instances(compute, compartment):
    return oci.pagination.list_call_get_all_results(
        compute.list_instances, compartment_id=compartment
    ).data


def wait_for_running(compute, instance_id, max_seconds=240):
    end = time.monotonic() + max_seconds
    while time.monotonic() < end:
        vm = compute.get_instance(instance_id).data
        print(f"Instance lifecycle: {vm.lifecycle_state}", flush=True)
        if vm.lifecycle_state == "RUNNING":
            return vm
        if vm.lifecycle_state in {"TERMINATING", "TERMINATED"}:
            raise RuntimeError(f"VM entered state {vm.lifecycle_state}")
        time.sleep(15)
    print("VM not RUNNING yet; will check again at next scheduled run.")
    return None


def send_email(vm):
    gmail = os.environ.get("GMAIL_ADDRESS", "").strip()
    app_password = os.environ.get("GMAIL_APP_PASSWORD", "").strip().replace(" ", "")
    destination = os.environ.get("NOTIFY_EMAIL", "").strip()
    if not (gmail and app_password and destination):
        print("Email not configured: add GMAIL_ADDRESS, GMAIL_APP_PASSWORD, NOTIFY_EMAIL secrets. Workflow stays enabled.")
        return False

    msg = EmailMessage()
    msg["From"] = gmail
    msg["To"] = destination
    msg["Subject"] = "Oracle Mumbai A1 SERVER RUNNING - MMEC"
    msg.set_content(
        "Oracle Mumbai server is RUNNING.\n\n"
        f"Name: {vm.display_name}\n"
        f"Region: {REGION}\n"
        "Requested shape: VM.Standard.A1.Flex (1 OCPU, 12 GB RAM)\n"
        f"State: {vm.lifecycle_state}\n"
        f"Instance OCID: {vm.id}\n\n"
        "Open Oracle Cloud Console > Compute > Instances to get the public IP.\n"
        "If launched using the updated script, n8n setup was requested via cloud-init.\n"
        "n8n setup and boot security must still be verified separately.\n"
        "The GitHub retry workflow will now be disabled if GitHub API authorizes it.\n"
    )
    with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=30) as smtp:
        smtp.login(gmail, app_password)
        smtp.send_message(msg)
    print("Success email was accepted by SMTP. Delivery to inbox is not guaranteed.")
    return True


def on_running(vm):
    print(f"VM is RUNNING: {vm.display_name} / {vm.id}")
    output("server_ready", "true")
    if send_email(vm):
        output("email_sent", "true")
        telegram(f"Oracle server RUNNING: {INSTANCE_NAME}. Email request sent; stopping GitHub retry workflow.")


def main():
    output("server_ready", "false")
    output("email_sent", "false")
    compute = client()
    compartment = need("OCI_COMPARTMENT_OCID")
    instances = list_instances(compute, compartment)

    matches = [vm for vm in instances if vm.display_name == INSTANCE_NAME
               and vm.lifecycle_state not in {"TERMINATED", "TERMINATING"}]
    if matches:
        vm = matches[0]
        print(f"Existing target: {vm.display_name} / {vm.lifecycle_state}")
        if vm.lifecycle_state == "RUNNING":
            on_running(vm)
        elif vm.lifecycle_state in {"PROVISIONING", "STARTING"}:
            ready_vm = wait_for_running(compute, vm.id, max_seconds=120)
            if ready_vm:
                on_running(ready_vm)
        else:
            print("Existing VM is not running. No duplicate VM will be created.")
            telegram(f"Oracle {INSTANCE_NAME} in state {vm.lifecycle_state}. Check Console.")
        return

    other_a1 = [vm for vm in instances
                if vm.shape == "VM.Standard.A1.Flex"
                and vm.lifecycle_state not in {"TERMINATED", "TERMINATING"}]
    if other_a1:
        print("Another A1 VM exists in this compartment. No new VM created (safety guard).")
        return

    metadata = {"ssh_authorized_keys": need("OCI_SSH_PUBLIC_KEY")}
    if CLOUD_INIT_FILE.is_file():
        metadata["user_data"] = base64.b64encode(CLOUD_INIT_FILE.read_bytes()).decode("ascii")
        print("Will request cloud-init Docker+n8n on VM first boot. Not a reclamation guarantee.")
    else:
        print("No cloud-init-n8n.yml file found; VM would launch without automatic n8n installation.")

    spec = oci.core.models.LaunchInstanceDetails(
        availability_domain=need("OCI_AVAILABILITY_DOMAIN"),
        compartment_id=compartment,
        display_name=INSTANCE_NAME,
        shape="VM.Standard.A1.Flex",
        shape_config=oci.core.models.LaunchInstanceShapeConfigDetails(
            ocpus=1.0, memory_in_gbs=12.0,
        ),
        source_details=oci.core.models.InstanceSourceViaImageDetails(
            source_type="image", image_id=need("OCI_IMAGE_OCID"),
            boot_volume_size_in_gbs=50,
        ),
        create_vnic_details=oci.core.models.CreateVnicDetails(
            subnet_id=need("OCI_SUBNET_OCID"), assign_public_ip=True,
        ),
        metadata=metadata,
    )

    print(f"Requesting VM {INSTANCE_NAME}: 1 OCPU, 12 GB, Mumbai.")
    try:
        response = compute.launch_instance(spec)
    except oci.exceptions.ServiceError as err:
        error_message = (err.message or "").lower()
        if "out of host capacity" in error_message or "out of capacity" in error_message:
            print("Out of host capacity. Next scheduled run will retry.")
            return
        print(f"OCI request failed HTTP {err.status}: {err.code}: {err.message}")
        raise

    vm = response.data
    print(f"VM launch accepted: {vm.id} / {vm.lifecycle_state}")
    telegram(f"Oracle accepted VM creation for {INSTANCE_NAME}; waiting for RUNNING.")
    ready_vm = wait_for_running(compute, vm.id, max_seconds=240)
    if ready_vm:
        on_running(ready_vm)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"FAILED: {type(exc).__name__}: {exc}", file=sys.stderr)
        sys.exit(1)
