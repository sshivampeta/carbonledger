"""Map FOCUS line items to physical usage: vCPU-hours, memory, storage, network or GPU.

Each line item becomes zero or more Usage components. A line that cannot be mapped
becomes a single "unmapped" component, which the estimator handles with a spend-based
fallback and reports separately.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from carbonledger.reference import coefficients

COMPUTE = "compute"  # quantity in vCPU-hours; key = instance type or processor family
GPU = "gpu"  # quantity in GPU-hours; key = GPU processor
MEMORY = "memory"  # quantity in GB-hours
STORAGE = "storage"  # quantity in TB-hours
NETWORK = "network"  # quantity in GB transferred
UNMAPPED = "unmapped"  # spend-based fallback
SKIP = "skip"  # counted elsewhere (inbound transfer, provisioned IOPS)

HOURS_PER_MONTH = 730.0


@dataclass(frozen=True)
class Usage:
    kind: str
    factor: float = 1.0  # multiply ConsumedQuantity by this to get the kind's unit
    key: str = ""
    instance: str = ""  # instance type, when known (for memory overage and embodied)
    provider_table: str = ""  # which instance table the instance came from
    storage_class: str = ""  # ssd, hdd or unknown
    replication: tuple[float, float] = (1.0, 1.0)
    note: str = field(default="", compare=False)


def _unit(u: str) -> str:
    return re.sub(r"[\s_\-/()]+", "", u.lower())


HOUR_UNITS = {"hours", "hour", "hrs", "hr", "1hour", "unitshour", "instancehours"}
VCPU_HOUR_UNITS = {"vcpuhours", "vcpuhour", "vcpuhrs", "vcorehours", "vcorehour", "corehours", "corehour"}
OCPU_HOUR_UNITS = {"ocpuperhour", "ocpuhours", "ocpuhour"}
MEM_HOUR_UNITS = {
    "gbhours",
    "gbhour",
    "gibhours",
    "gibhour",
    "gigabyteperhour",
    "gigabytehours",
    "gibibytehour",
    "gibibytehours",
    "gbhrs",
}
MEM_SECOND_UNITS = {"lambdagbseconds", "gbseconds", "gbsecond", "gibibyteseconds", "gibibytesecond"}
STORAGE_MONTH_UNITS = {
    "gbmonths",
    "gbmonth",
    "gbmo",
    "gbmonthly",
    "gibmonth",
    "gibmonths",
    "gigabytemonth",
    "gigabytemonths",
    "gibibytemonth",
    "gibibytemonths",
    "gigabytestoragecapacitypermonth",
    "tbmonth",
    "tbmonths",
    "1gbmonth",
}
BYTE_SECOND_UNITS = {"byteseconds", "bytesecond"}
GB_UNITS = {
    "gb",
    "gigabytes",
    "gigabyte",
    "gib",
    "gibibyte",
    "gibibytes",
    "1gb",
    "gbofdatatransferred",
    "tb",
    "terabytes",
}

AWS_INSTANCE_RE = re.compile(
    r"\b((?:db|cache|ml)\.)?([a-z][a-z0-9-]*\d[a-z0-9-]*)\.(nano|micro|small|medium|large|\d*xlarge|metal(?:-\d+xl)?)\b"
)
AZURE_SERIES_RE = re.compile(r"series\s*-\s*([a-z0-9 ]+?)(?:/|\s-\s|$)")
AZURE_ARM_RE = re.compile(r"\bstandard_([a-z0-9]+)(?:_(v\d+))?\b")
GCP_CORE_RE = re.compile(r"\b([a-z]\d[a-z]?)\s+(?:custom\s+)?(?:instance\s+)?core\b")
GCP_RAM_RE = re.compile(r"\b([a-z]\d[a-z]?)\s+(?:custom\s+)?(?:extended\s+)?(?:instance\s+)?ram\b")
GCP_GPU_RE = re.compile(r"\b(nvidia\s+[a-z0-9 ]+?)\s+gpu\b")

NETWORK_WORDS = re.compile(
    r"transfer|bandwidth|egress|internet|inter-?region|inter-?zone|between|cdn|cloudfront|data processed|"
    r"networking|outbound|\bout\b"
)
INBOUND_WORDS = re.compile(r"transfer in\b|\bin per\b|inbound|ingress|data transfer in|\bin to\b|\bin from\b")
SSD_WORDS = re.compile(r"ssd|gp2|gp3|io1|io2|premium|nvme|hyperdisk|ultra disk|pd-balanced|balanced pd|local ssd")
HDD_WORDS = re.compile(r"hdd|st1|sc1|magnetic|pd-standard|standard pd|cold|archive|glacier|nearline|coldline|tape")
OBJECT_WORDS = re.compile(r"\bs3\b|simple storage|blob|object|cloud storage|tables? -|objectstore|bucket")
SNAPSHOT_WORDS = re.compile(r"snapshot|backup")
BLOCK_WORDS = re.compile(r"\bebs\b|managed disk|provisioned storage|persistent disk|\bpd\b|block|volume|disk")
FILE_WORDS = re.compile(r"\befs\b|elastic file|file ?storage|filestore|files\b")
# Azure managed disks are billed per disk-month by tier; size in GiB per tier number.
AZURE_DISK_TIER_GIB = {
    1: 4,
    2: 8,
    3: 16,
    4: 32,
    6: 64,
    10: 128,
    15: 256,
    20: 512,
    30: 1024,
    40: 2048,
    50: 4096,
    60: 8192,
    70: 16384,
    80: 32767,
}
AZURE_DISK_RE = re.compile(r"managed disks?\s*-\s*([pes])(\d+)\b")
SKIP_WORDS = re.compile(r"iops|throughput|operations|requests?\b|api calls")


def _replication(text: str, service: str) -> tuple[float, float]:
    t = f"{text} {service.lower()}"
    if "grs" in t or "geo-redundant" in t or "multi-region" in t or "dual-region" in t:
        return (6.0, 6.0)
    if "one zone" in t or "onezone" in t or "reduced redundancy" in t:
        return (2.0, 2.0)
    if SNAPSHOT_WORDS.search(t):
        return (3.0, 3.0)
    if OBJECT_WORDS.search(t):
        return (3.0, 6.0)
    if FILE_WORDS.search(t):
        return (2.0, 3.0)
    if BLOCK_WORDS.search(t) or "lrs" in t or "zrs" in t:
        return (2.0, 3.0)
    return (1.0, 3.0)


def _storage_class(text: str, service: str) -> str:
    t = f"{text} {service.lower()}"
    if SSD_WORDS.search(t):
        return "ssd"
    if HDD_WORDS.search(t) or OBJECT_WORDS.search(t) or SNAPSHOT_WORDS.search(t):
        return "hdd"
    return "unknown"


def _aws_instance(text: str) -> str | None:
    inst = coefficients()["instances"]["aws"]
    for m in AWS_INSTANCE_RE.finditer(text):
        prefix, family, size = m.group(1) or "", m.group(2), m.group(3)
        name = f"{prefix}{family}.{size}"
        if name in inst:
            return name
        if f"{family}.{size}" in inst:
            return f"{family}.{size}"
        return f"{family}.{size}"  # unknown type: vCPUs guessed from the size
    return None


def _azure_instance(text: str) -> str | None:
    inst = coefficients()["instances"]["azure"]
    m = AZURE_ARM_RE.search(text)
    if m:
        name = m.group(1) + (f" {m.group(2)}" if m.group(2) else "")
        if name in inst:
            return name
    m = AZURE_SERIES_RE.search(text)
    if m:
        name = re.sub(r"\s+", " ", m.group(1)).strip()
        if name in inst:
            return name
    return None


def guess_vcpus_from_size(size: str) -> float:
    if size in ("nano", "micro", "small", "medium"):
        return 1.0
    if size == "large":
        return 2.0
    if size == "xlarge":
        return 4.0
    m = re.match(r"(\d+)xlarge", size)
    if m:
        return 4.0 * int(m.group(1))
    return 96.0 if size.startswith("metal") else 2.0


def classify(provider: str, service: str, category: str, unit: str, text: str) -> list[Usage]:
    u = _unit(unit)
    svc = service.lower()
    cat = category.lower()

    if INBOUND_WORDS.search(text) and (u in GB_UNITS or NETWORK_WORDS.search(text)):
        return [Usage(SKIP, note="inbound transfer, counted by the sender")]

    # Compute billed per instance-hour.
    if u in HOUR_UNITS:
        if provider in ("aws", "other"):
            inst = _aws_instance(text)
            if inst and ("instance" in text or "usage" in text or "node" in text or AWS_INSTANCE_RE.search(text)):
                return [Usage(COMPUTE, key=inst, instance=inst, provider_table="aws")]
        if provider in ("azure", "other"):
            inst = _azure_instance(text)
            if inst:
                return [Usage(COMPUTE, key=inst, instance=inst, provider_table="azure")]
        if provider == "gcp":
            m = GCP_GPU_RE.search(text)
            if m:
                return [Usage(GPU, key=m.group(1).strip().replace(" ", "-"))]
            m = GCP_CORE_RE.search(text)
            if m:
                return [Usage(COMPUTE, key=m.group(1))]
            m = GCP_RAM_RE.search(text)
            if m:
                return [Usage(MEMORY)]
        if "vcpu" in text or "vcore" in text:
            return [Usage(COMPUTE)]
        return [Usage(UNMAPPED, note="hourly charge with no instance type")]

    if u in VCPU_HOUR_UNITS:
        if provider == "gcp":
            m = GCP_CORE_RE.search(text)
            return [Usage(COMPUTE, key=m.group(1) if m else "")]
        return [Usage(COMPUTE)]
    if u in OCPU_HOUR_UNITS:
        return [Usage(COMPUTE, factor=2.0, note="1 OCPU = 2 vCPUs")]

    if u in MEM_HOUR_UNITS:
        core = GCP_CORE_RE.search(text) if provider == "gcp" else None
        if core:
            return [Usage(COMPUTE, key=core.group(1))]
        if "gpu" in text:
            return [Usage(UNMAPPED)]
        return [Usage(MEMORY)]
    if u in MEM_SECOND_UNITS:
        gb_hours = 1 / 3600
        if "lambda" in svc or "lambda" in text or "function" in svc:
            # AWS Lambda allocates CPU in proportion to memory: 1,769 MB = 1 vCPU.
            return [
                Usage(MEMORY, factor=gb_hours),
                Usage(COMPUTE, factor=gb_hours / 1.769, note="Lambda: 1,769 MB per vCPU"),
            ]
        return [Usage(MEMORY, factor=gb_hours)]

    if u in STORAGE_MONTH_UNITS or u in BYTE_SECOND_UNITS:
        if u in BYTE_SECOND_UNITS:
            factor = 1 / 1e12 / 3600  # byte-seconds -> TB-hours
        elif u.startswith("tb"):
            factor = HOURS_PER_MONTH
        else:
            factor = HOURS_PER_MONTH / 1000  # GB-months -> TB-hours
        if SKIP_WORDS.search(text) and "storage" not in text:
            return [Usage(SKIP, note="storage performance charge")]
        return [
            Usage(
                STORAGE,
                factor=factor,
                storage_class=_storage_class(text, service),
                replication=_replication(text, service),
            )
        ]

    if u in GB_UNITS:
        factor = 1000.0 if u.startswith("t") else 1.0
        if NETWORK_WORDS.search(text) or "network" in cat or "content delivery" in svc:
            return [Usage(NETWORK, factor=factor)]
        return [Usage(UNMAPPED, note="GB charge that is not data transfer")]

    if provider in ("azure", "other") and "managed disk" in text:
        m = AZURE_DISK_RE.search(text)
        if "operations" in text or "transactions" in text:
            return [Usage(SKIP, note="disk operations")]
        if m and int(m.group(2)) in AZURE_DISK_TIER_GIB and ("month" in u or "hour" in u):
            gib = AZURE_DISK_TIER_GIB[int(m.group(2))] * 1.073741824  # GiB -> GB
            per = HOURS_PER_MONTH if "month" in u else 1.0  # disk-months or disk-hours
            cls = "ssd" if m.group(1) in "pe" else "hdd"
            return [
                Usage(
                    STORAGE,
                    factor=gib * per / 1000,
                    storage_class=cls,
                    replication=_replication(text, service),
                    note=f"Azure disk tier {m.group(1).upper()}{m.group(2)}",
                )
            ]

    if "iops" in u or "throughput" in u or "throughput" in text:
        return [Usage(SKIP, note="storage performance charge")]
    return [Usage(UNMAPPED)]
