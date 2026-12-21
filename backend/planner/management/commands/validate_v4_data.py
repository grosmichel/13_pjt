from .import_v4_data import Command as ImportCommand


class Command(ImportCommand):
    help = "v4 초기 상태와 DB를 비교한다. 파일과 DB를 변경하지 않는다."
    verify_only = True
