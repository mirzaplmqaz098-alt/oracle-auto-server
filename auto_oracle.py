"""Create at most one named OCI Ampere A1 VM, or check its current status.

Use GitHub Actions secrets for all OCI credentials. No CLI or local PC needed.
"""

import atexit
import os
import sys
import tempfile
import urllib.parse
import urllib.request

import oci


INSTANCE_NAME = os.environ.get("OCI_INSTANCE_NAME", "mmec-oracle-a1")
REGION = os.environ.get("OCI_REGION", "ap-mumbai-1")


def need(name):
    value = os.environ.get(name, "").strip()
    if not value:
        raise ValueError(f"Required Actions secret is missing: {name}")
    return value


def notify(message):
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    chat_id = os.environ.get("TELEGRAM_CHAT_ID")
    if not (token and chat_id):
        return
    data = urllib.parse.urlencode({"chat_id": chat_id, "text": message}).encode()
    try:
        req = urllib.request.Request(
            f"https://api.telegram.org/bot{token}/sendMessage", data=data, method="POST"
        )
        with urllib.request.urlopen(req, timeout=12) as response:
            response.read()
    except Exception as error:
        print(f"Telegram notice was not delivered: {type(error).__name__}")


def make_client():
    # GitHub Actions secret may be multi-line PEM, or have escaped newlines.
    pem = need("OCI_PRIVATE_KEY").replace("\\n", "\n") + "\n"
    handle, path = tempfile.mkstemp(prefix="oci-key-", suffix=".pem")
    os.chmod(path, 0o600)
    with os.fdopen(handle, "w", encoding="utf-8") as keyfile:
        keyfile.write(pem)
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


def find_instances(client, compartment):
    return oci.pagination.list_call_get_all_results(
        client.list_instances, compartment_id=compartment
    ).data


def main():
    client = make_client()
    compartment = need("OCI_COMPARTMENT_OCID")
    matches = [
        instance for instance in find_instances(client, compartment)
        if instance.display_name == INSTANCE_NAME
        and instance.lifecycle_state != "TERMINATED"
    ]
    if matches:
        for instance in matches:
            print(f"Existing VM: {instance.display_name} / {instance.lifecycle_state}")
            if instance.lifecycle_state == "STOPPED":
                notify(f"Oracle VM stopped: {INSTANCE_NAME}. Check Oracle Console.")
        # Do not launch additional instances when one exists.
        return

    # Guardrail: do not automatically allocate A1 RAM on top of another active A1
    # instance in this compartment. Check other compartments manually too.
    other_a1 = [
        item for item in find_instances(client, compartment)
        if item.shape == "VM.Standard.A1.Flex"
        and item.lifecycle_state not in ("TERMINATED", "TERMINATING")
    ]
    if other_a1:
        print("Another A1 instance is active. Stopping to avoid exceeding free allocation.")
        notify("Oracle auto-create paused: another A1 instance already uses resources.")
        return

    print(f"Trying {INSTANCE_NAME} in {REGION}, 1 OCPU / 12 GB RAM")
    spec = oci.core.models.LaunchInstanceDetails(
        availability_domain=need("OCI_AVAILABILITY_DOMAIN"),
        compartment_id=compartment,
        display_name=INSTANCE_NAME,
        shape="VM.Standard.A1.Flex",
        shape_config=oci.core.models.LaunchInstanceShapeConfigDetails(
            ocpus=1.0,
            memory_in_gbs=12.0,
        ),
        source_details=oci.core.models.InstanceSourceViaImageDetails(
            source_type="image",
            image_id=need("OCI_IMAGE_OCID"),
            boot_volume_size_in_gbs=50,
        ),
        create_vnic_details=oci.core.models.CreateVnicDetails(
            subnet_id=need("OCI_SUBNET_OCID"),
            assign_public_ip=True,
        ),
        metadata={"ssh_authorized_keys": need("OCI_SSH_PUBLIC_KEY")},
    )
    try:
        result = client.launch_instance(spec)
    except oci.exceptions.ServiceError as error:
        message = (error.message or "").lower()
        if "out of host capacity" in message or "out of capacity" in message:
            print("Out of host capacity. Will retry at the next scheduled run.")
            return
        print(f"OCI request failed (HTTP {error.status}, {error.code}): {error.message}")
        raise

    vm = result.data
    print(f"VM create request accepted: {vm.display_name} / {vm.lifecycle_state}")
    notify(f"Oracle Mumbai server create request accepted! {INSTANCE_NAME} / 1 OCPU / 12 GB. Check Console for RUNNING status and IP.")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"FAILED: {type(exc).__name__}: {exc}", file=sys.stderr)
        sys.exit(1)
