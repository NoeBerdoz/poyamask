"""Identities of the two student exports approved for the demonstration."""

from dataclasses import dataclass
from pathlib import Path

MODEL_DIR = Path("models/student")
REGISTRY_MODEL = "pii-student-demo"


@dataclass(frozen=True)
class DemoStudent:
    name: str
    threshold: float
    artifact_bytes: int
    artifact_sha256: str
    selection_sha256: str
    source_checkpoint_sha256: str
    training_run_id: str
    training_job: str
    files_sha256: str
    archive_sha256: str

    @property
    def folder(self) -> Path:
        return MODEL_DIR / self.name

    @property
    def selection(self) -> Path:
        return self.folder.with_suffix(".json")

    @property
    def archive(self) -> Path:
        return self.folder.with_suffix(".tar.gz")

    @property
    def object_name(self) -> str:
        return f"runs/demo-students/models/{self.archive_sha256}/model.tar.gz"

    def export_tags(self) -> dict[str, str]:
        return {
            "export.artifact_sha256": self.artifact_sha256,
            "export.selection_sha256": self.selection_sha256,
            "export.source_checkpoint_sha256": self.source_checkpoint_sha256,
        }


DELIVERED = DemoStudent(
    name="student-distilled-int8",
    threshold=0.40,
    artifact_bytes=154172538,
    artifact_sha256="442105aa5d684f4d749ffc51ccb8a3040932e69d82f6ad4be2489c06682d8560",
    selection_sha256="47f8066fc47de3f4a5310176865fd5e5706f58f0181bee876514549c3d638c82",
    source_checkpoint_sha256="a551e7b500eb9b05346356d81f684947b70d45db2b7a7a4ab1a7b107f05bfd3a",
    training_run_id="68b15592b8674cc29f3685e9321796c0",
    training_job="projects/517094606847/locations/us-central1/customJobs/7694925332352073728",
    files_sha256="9e26f5444bbe5431be9639103795111da17b9b5a7178c363bd1c8e60ae9a9125",
    archive_sha256="a450a8ca0c3acfc61f87dde1958cc4d094c0b47549b6498e19aba6f3a602dc11",
)
CONTROL = DemoStudent(
    name="student-control-int8",
    threshold=0.65,
    artifact_bytes=154172536,
    artifact_sha256="e059cba3a4f6408e6d3366756b44b7c629db3cc8ee9fb5ad594614ba1efff5d8",
    selection_sha256="ab653d3e99bccf5878fac69ab6fea8b1fb8b9cc48288c030f2553e1c158c2624",
    source_checkpoint_sha256="45cd092b53e61c77c6eb37e6f84368ec19de4feeede7fffa658e6fa72eac5ea3",
    training_run_id="3e8bb10357ba48f09fb9f188b7ad020e",
    training_job="projects/517094606847/locations/us-central1/customJobs/4936470560587644928",
    files_sha256="0f1fcf24506b85444e66b9b5969b54671b878bc0fae56e5e8be23c0852a99605",
    archive_sha256="2adadd6ea3e4a848b484f31c8646806d89f32c6442e7966f79840facc6c79599",
)
BY_ARCHIVE = {student.archive_sha256: student for student in (DELIVERED, CONTROL)}
