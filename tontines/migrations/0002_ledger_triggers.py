"""Registre définitif au niveau de la base (PostgreSQL) : UPDATE et DELETE interdits.

Même un accès direct à la base ou un bug applicatif ne peut pas réécrire
l'historique. Sans effet sous SQLite (développement), où la garde applicative
des modèles s'applique seule.
"""
from django.db import migrations

TABLES = [
    "tontines_membership", "tontines_payment", "tontines_paymentcheck", "tontines_draw",
    "tontines_payout", "tontines_payoutitem", "tontines_payoutconfirmation",
    "tontines_payoutreferencecorrection",
]

FUNC = """
CREATE OR REPLACE FUNCTION akandray_ledger_readonly() RETURNS trigger AS $$
BEGIN
  RAISE EXCEPTION 'Akandray : le registre % est définitif (% interdit)', TG_TABLE_NAME, TG_OP;
END;
$$ LANGUAGE plpgsql;
"""


def forwards(apps, schema_editor):
    if schema_editor.connection.vendor != "postgresql":
        return
    schema_editor.execute(FUNC, params=None)  # pas d'interpolation : le SQL contient des %
    for t in TABLES:
        schema_editor.execute(
            f"CREATE TRIGGER {t}_readonly BEFORE UPDATE OR DELETE ON {t} "
            f"FOR EACH ROW EXECUTE FUNCTION akandray_ledger_readonly();"
        )
    # Une inscription ne se supprime pas.
    schema_editor.execute(
        "CREATE TRIGGER tontines_user_nodelete BEFORE DELETE ON tontines_user "
        "FOR EACH ROW EXECUTE FUNCTION akandray_ledger_readonly();"
    )


def backwards(apps, schema_editor):
    if schema_editor.connection.vendor != "postgresql":
        return
    for t in TABLES:
        schema_editor.execute(f"DROP TRIGGER IF EXISTS {t}_readonly ON {t};")
    schema_editor.execute("DROP TRIGGER IF EXISTS tontines_user_nodelete ON tontines_user;")
    schema_editor.execute("DROP FUNCTION IF EXISTS akandray_ledger_readonly();")


class Migration(migrations.Migration):
    dependencies = [("tontines", "0001_initial")]
    operations = [migrations.RunPython(forwards, backwards)]
