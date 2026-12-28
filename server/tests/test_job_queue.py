from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest
from sqlalchemy import delete

from src.adapters.storage.database import build_engine
from src.adapters.storage.jobs import JobQueue, jobs
from src.domain.jobs import JobStatus
from src.domain.profiles import Profile


@pytest.fixture
def queue(database_url):
    engine = build_engine(database_url)
    yield JobQueue(engine)
    with engine.begin() as connection:
        connection.execute(delete(jobs))
    engine.dispose()


def test_job_and_profile_snapshot_survive_repository_restart(
    queue, database_url, profile_settings
):
    profile = Profile(id=uuid4(), **profile_settings)
    job_id = uuid4()
    queue.enqueue(job_id, profile, now=100)
    queue.engine.dispose()

    restarted_engine = build_engine(database_url)
    job = JobQueue(restarted_engine).get(job_id)
    assert job is not None
    assert job.status is JobStatus.QUEUED
    assert job.profile == profile
    restarted_engine.dispose()


def test_expired_job_is_reclaimed_and_its_old_worker_cannot_finish(
    queue, profile_settings
):
    job_id = uuid4()
    queue.enqueue(job_id, Profile(id=uuid4(), **profile_settings), now=200)

    first = queue.claim(now=200, lease_seconds=10)
    assert first is not None and first.id == job_id
    assert queue.claim(now=209, lease_seconds=10) is None

    second = queue.claim(now=210, lease_seconds=10)
    assert second is not None and second.id == job_id
    assert second.claim_id != first.claim_id
    assert not queue.finish(first, error=None)
    assert queue.finish(second, error=None)
    finished = queue.get(job_id)
    assert finished is not None
    assert finished.status is JobStatus.SUCCEEDED
    assert finished.claim_id == second.claim_id


def test_only_one_worker_can_claim_the_same_job(queue, profile_settings):
    job_id = uuid4()
    queue.enqueue(job_id, Profile(id=uuid4(), **profile_settings), now=300)

    with ThreadPoolExecutor(max_workers=2) as pool:
        claims = list(
            pool.map(lambda _: queue.claim(now=300, lease_seconds=10), range(2))
        )

    assert [claim.id for claim in claims if claim is not None] == [job_id]


def test_lease_renewal_keeps_a_long_job_with_its_current_worker(
    queue, profile_settings
):
    job_id = uuid4()
    queue.enqueue(job_id, Profile(id=uuid4(), **profile_settings), now=100)
    first = queue.claim(now=100, lease_seconds=10)

    assert first is not None
    assert queue.renew(first, now=108, lease_seconds=10)
    assert queue.claim(now=110, lease_seconds=10) is None
    assert not queue.renew(first, now=118, lease_seconds=10)
    second = queue.claim(now=118, lease_seconds=10)
    assert second is not None
    assert not queue.renew(first, now=119, lease_seconds=10)
    assert queue.renew(second, now=119, lease_seconds=10)
    assert queue.finish(second, error=None)
    assert not queue.renew(second, now=120, lease_seconds=10)


def test_job_fails_after_three_expired_reservations(queue, profile_settings):
    job_id = uuid4()
    queue.enqueue(job_id, Profile(id=uuid4(), **profile_settings), now=400)

    for now in (400, 410, 420):
        claim = queue.claim(now=now, lease_seconds=10)
        assert claim is not None and claim.id == job_id

    assert queue.claim(now=430, lease_seconds=10) is None
    job = queue.get(job_id)
    assert job is not None and job.status is JobStatus.FAILED
    assert job.error
