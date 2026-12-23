import logging

from django.db import transaction

from ..models import PendingFileDeletion, SequenceFile


logger = logging.getLogger(__name__)


@transaction.atomic
def delete_sequence_file(sequence_file):
    name = sequence_file.file.name
    sequence_file.delete()
    if name:
        pending, _ = PendingFileDeletion.objects.select_for_update().get_or_create(name=name)
        transaction.on_commit(lambda: clean_up_file(pending.pk), robust=True)


@transaction.atomic
def clean_up_file(pending_id):
    """Serialize retries and leave the job in place on storage failure."""
    pending = PendingFileDeletion.objects.select_for_update().filter(pk=pending_id).first()
    if pending is None:
        return True

    # Another record may still own the path or have reclaimed it since deletion.
    if not SequenceFile.objects.filter(file=pending.name).exists():
        storage = SequenceFile._meta.get_field("file").storage
        try:
            storage.delete(pending.name)
        except FileNotFoundError:
            pass
        except Exception as exc:
            logger.warning("File cleanup %s pending retry (%s)", pending_id, type(exc).__name__)
            return False

    pending.delete()
    return True
