from django.core.management.base import BaseCommand

from matriculas.services import rotina_diaria


class Command(BaseCommand):
    help = ('Lembretes de vencimento, mensalidades em atraso (avisa o reitor) e cobranças '
            'que faltaram no Asaas. Rode uma vez por dia.')

    def handle(self, *args, **options):
        resumo = rotina_diaria()
        self.stdout.write(', '.join(f'{k}: {v}' for k, v in resumo.items()))
