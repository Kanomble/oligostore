"""Synthetic display fixture, with no experimental sequence or sample data."""
from io import StringIO

from Bio import SeqIO
from Bio.Seq import Seq
from Bio.SeqFeature import CompoundLocation, FeatureLocation, SeqFeature
from Bio.SeqRecord import SeqRecord
from django.core.files.uploadedfile import SimpleUploadedFile

from core.models import SequenceFile


def circular_example(owner):
    record = SeqRecord(Seq("N" * 6400), id="Atlas-04", description="Synthetic annotation inventory",
                       annotations={"molecule_type": "DNA", "topology": "circular"})
    for label, kind, start, end, strand in [
        ("Boundary", "misc_feature", 6091, 286, 1),
        ("North arc", "gene", 378, 1285, 1),
        ("Index A", "repeat_region", 741, 884, -1),
        ("Index B", "repeat_region", 894, 981, 1),
        ("Field 01", "misc_feature", 984, 1190, -1),
        ("East block", "CDS", 1381, 2310, -1),
        ("Survey", "gene", 1640, 2095, 1),
        ("Beacon", "misc_feature", 2421, 2520, -1),
        ("South arc", "repeat_region", 2660, 3480, 1),
        ("Field 02", "misc_feature", 3090, 3280, 1),
        ("Delta", "gene", 3605, 4050, -1),
        ("West block", "CDS", 4130, 5300, 1),
        ("Overlap", "misc_feature", 4250, 4940, -1),
        ("Reference", "repeat_region", 4570, 4730, 1),
        ("Flag", "misc_feature", 5421, 5470, 1),
        ("Field 03", "gene", 5580, 5960, -1),
    ]:
        if start > end:
            location = CompoundLocation([FeatureLocation(start - 1, 6400, strand), FeatureLocation(0, end, strand)])
        else:
            location = FeatureLocation(start - 1, end, strand)
        record.features.append(SeqFeature(location, type=kind, qualifiers={"label": [label]}))
    output = StringIO()
    SeqIO.write([record], output, "genbank")
    return SequenceFile.objects.create(
        name="Atlas collection", uploaded_by=owner, file_type="genbank",
        file=SimpleUploadedFile("atlas.gb", output.getvalue().encode()),
    )
