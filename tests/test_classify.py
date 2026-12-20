import pytest

from carbonledger import classify as C


def one(*args):
    out = C.classify(*args)
    assert len(out) == 1
    return out[0]


@pytest.mark.parametrize(
    "text,instance",
    [
        ("$0.192 per on demand linux m5.xlarge instance hour", "m5.xlarge"),
        ("$1.624 per on demand linux g5.4xlarge instance hour", "g5.4xlarge"),
        ("$0.342 per rds db.m5.large multi-az instance hour running postgresql", "db.m5.large"),
        ("boxusage:c7i.metal-24xl", "c7i.metal-24xl"),
    ],
)
def test_aws_instances(text, instance):
    u = one("aws", "Amazon Elastic Compute Cloud", "Compute", "Hours", text)
    assert u.kind == C.COMPUTE and u.instance == instance


def test_unknown_aws_instance_still_compute():
    u = one("aws", "Amazon Elastic Compute Cloud", "Compute", "Hours", "on demand linux zz9.4xlarge instance hour")
    assert u.kind == C.COMPUTE and u.instance == "zz9.4xlarge"
    assert C.guess_vcpus_from_size("4xlarge") == 16


@pytest.mark.parametrize(
    "text,instance",
    [
        ("virtual machines dv3/dsv3 series - d2 v3/d2s v3 - us south central", "d2 v3"),
        ("virtual machines ev5 series - e8 v5 - us east", "e8 v5"),
        ("standard_d4s_v3", "d4s v3"),
    ],
)
def test_azure_instances(text, instance):
    u = one("azure", "Virtual Machines", "Compute", "Hours", text)
    assert u.kind == C.COMPUTE and u.instance == instance


def test_gcp_core_ram_gpu():
    assert one("gcp", "Compute Engine", "Compute", "Hours", "n2 instance core running in americas").key == "n2"
    assert one("gcp", "Compute Engine", "Compute", "GiB Hours", "n2 instance ram running in americas").kind == C.MEMORY
    g = one("gcp", "Compute Engine", "Compute", "Hours", "nvidia tesla t4 gpu running in netherlands")
    assert g.kind == C.GPU and g.key == "nvidia-tesla-t4"


def test_storage_classes_and_replication():
    ebs = one("aws", "Amazon Elastic Compute Cloud", "Storage", "GB-Months", "gp3 provisioned storage")
    assert ebs.kind == C.STORAGE and ebs.storage_class == "ssd" and ebs.replication == (2.0, 3.0)
    s3 = one("aws", "Amazon Simple Storage Service", "Storage", "GB-Months", "per gb - first 50 tb / month of storage")
    assert s3.storage_class == "hdd" and s3.replication == (3.0, 6.0)
    grs = one("azure", "Storage", "Storage", "GB/Month", "hot grs data stored")
    assert grs.replication == (6.0, 6.0)
    assert abs(ebs.factor - 0.73) < 1e-9  # GB-months -> TB-hours


def test_network_and_inbound():
    assert one("aws", "EC2", "Networking", "GB", "$0.09 per gb - data transfer out").kind == C.NETWORK
    assert one("aws", "EC2", "Networking", "GB", "$0.000 per gb - data transfer in per month").kind == C.SKIP
    assert one("aws", "CloudWatch", "Management", "GB", "logs ingested").kind == C.UNMAPPED


def test_lambda_split():
    out = C.classify("aws", "AWS Lambda", "Compute", "Lambda-GB-Seconds", "aws lambda - total compute")
    kinds = sorted(u.kind for u in out)
    assert kinds == [C.COMPUTE, C.MEMORY]


def test_unmapped_hourly():
    nat = one("aws", "Amazon Virtual Private Cloud", "Networking", "Hours", "$0.045 per nat gateway hour")
    assert nat.kind == C.UNMAPPED
    assert one("aws", "EC2", "Storage", "IOPS-Months", "provisioned iops").kind == C.SKIP


def test_azure_managed_disk_tiers():
    u = one("azure", "Virtual Machines", "Compute", "Units/Month", "premium ssd managed disks - p30 lrs - us west 2")
    assert u.kind == C.STORAGE and u.storage_class == "ssd"
    assert u.factor == pytest.approx(1024 * 1.073741824 * 730 / 1000)
    h = one("azure", "Virtual Machines", "Compute", "Units/Month", "standard hdd managed disks - s50 - lrs - disk")
    assert h.storage_class == "hdd"
    ops = one("azure", "Storage", "Storage", "10K", "standard ssd managed disks - e4 - lrs - disk operations")
    assert ops.kind == C.SKIP
