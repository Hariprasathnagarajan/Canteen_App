import os
import sys
import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'canteen_backend.settings')
django.setup()

from django.db import connection

def align_schema():
    print("Aligning Cafeteria PostgreSQL schema to Django models...")
    with connection.cursor() as cursor:
        # Check existing columns
        cursor.execute("SELECT column_name FROM information_schema.columns WHERE table_name = 'api_menuitem'")
        menu_cols = set(r[0] for r in cursor.fetchall())

        if 'office_id' not in menu_cols:
            print("Adding office_id to api_menuitem...")
            cursor.execute("ALTER TABLE api_menuitem ADD COLUMN office_id bigint;")
            if 'kitchen_id' in menu_cols:
                cursor.execute("""
                    UPDATE api_menuitem m
                    SET office_id = k.office_id
                    FROM api_kitchen k
                    WHERE m.kitchen_id = k.id;
                """)
            cursor.execute("UPDATE api_menuitem SET office_id = (SELECT id FROM api_office WHERE is_active = true LIMIT 1) WHERE office_id IS NULL;")
            cursor.execute("ALTER TABLE api_menuitem ALTER COLUMN office_id SET NOT NULL;")
            cursor.execute("ALTER TABLE api_menuitem ADD CONSTRAINT fk_menuitem_office FOREIGN KEY (office_id) REFERENCES api_office(id) ON DELETE CASCADE;")
            print("[OK] api_menuitem office_id configured.")

        if 'kitchen_id' in menu_cols:
            print("Dropping kitchen_id from api_menuitem...")
            cursor.execute("ALTER TABLE api_menuitem DROP COLUMN kitchen_id CASCADE;")

        # Check api_order
        cursor.execute("SELECT column_name FROM information_schema.columns WHERE table_name = 'api_order'")
        order_cols = set(r[0] for r in cursor.fetchall())

        if 'office_id' not in order_cols:
            print("Adding office_id to api_order...")
            cursor.execute("ALTER TABLE api_order ADD COLUMN office_id bigint;")
            if 'kitchen_id' in order_cols:
                cursor.execute("""
                    UPDATE api_order o
                    SET office_id = k.office_id
                    FROM api_kitchen k
                    WHERE o.kitchen_id = k.id;
                """)
            cursor.execute("""
                UPDATE api_order o
                SET office_id = u.office_id
                FROM api_customuser u
                WHERE o.office_id IS NULL AND o.user_id = u.id;
            """)
            cursor.execute("ALTER TABLE api_order ADD CONSTRAINT fk_order_office FOREIGN KEY (office_id) REFERENCES api_office(id) ON DELETE SET NULL;")
            print("[OK] api_order office_id configured.")

        if 'kitchen_id' in order_cols:
            print("Dropping kitchen_id from api_order...")
            cursor.execute("ALTER TABLE api_order DROP COLUMN kitchen_id CASCADE;")

        # Check api_groceryclaimrequest
        cursor.execute("SELECT column_name FROM information_schema.columns WHERE table_name = 'api_groceryclaimrequest'")
        claim_cols = set(r[0] for r in cursor.fetchall())

        if 'office_id' not in claim_cols:
            print("Adding office_id to api_groceryclaimrequest...")
            cursor.execute("ALTER TABLE api_groceryclaimrequest ADD COLUMN office_id bigint;")
            if 'kitchen_id' in claim_cols:
                cursor.execute("""
                    UPDATE api_groceryclaimrequest g
                    SET office_id = k.office_id
                    FROM api_kitchen k
                    WHERE g.kitchen_id = k.id;
                """)
            cursor.execute("UPDATE api_groceryclaimrequest SET office_id = (SELECT id FROM api_office WHERE is_active = true LIMIT 1) WHERE office_id IS NULL;")
            cursor.execute("ALTER TABLE api_groceryclaimrequest ALTER COLUMN office_id SET NOT NULL;")
            cursor.execute("ALTER TABLE api_groceryclaimrequest ADD CONSTRAINT fk_groceryclaim_office FOREIGN KEY (office_id) REFERENCES api_office(id) ON DELETE RESTRICT;")
            print("[OK] api_groceryclaimrequest office_id configured.")

        if 'kitchen_id' in claim_cols:
            print("Dropping kitchen_id from api_groceryclaimrequest...")
            cursor.execute("ALTER TABLE api_groceryclaimrequest DROP COLUMN kitchen_id CASCADE;")

        # Check api_customuser
        cursor.execute("SELECT column_name FROM information_schema.columns WHERE table_name = 'api_customuser'")
        user_cols = set(r[0] for r in cursor.fetchall())
        if 'assigned_kitchen_id' in user_cols:
            print("Dropping assigned_kitchen_id from api_customuser...")
            cursor.execute("ALTER TABLE api_customuser DROP COLUMN assigned_kitchen_id CASCADE;")

        # Check api_financialtransaction
        cursor.execute("SELECT column_name FROM information_schema.columns WHERE table_name = 'api_financialtransaction'")
        tx_cols = set(r[0] for r in cursor.fetchall())
        if 'company_bill_id' in tx_cols:
            print("Dropping company_bill_id from api_financialtransaction...")
            cursor.execute("ALTER TABLE api_financialtransaction DROP COLUMN company_bill_id CASCADE;")

        # Drop obsolete tables
        cursor.execute("SELECT table_name FROM information_schema.tables WHERE table_schema = 'public'")
        all_tables = set(r[0] for r in cursor.fetchall())
        for obsolete in [
            'api_shifttokenallocation',
            'api_companybill',
            'api_tokenallocationauditlog',
            'api_tokenresetapproval',
            'api_entitytokenallocation',
            'api_kitchen'
        ]:
            if obsolete in all_tables:
                print(f"Dropping obsolete table: {obsolete}...")
                cursor.execute(f"DROP TABLE IF EXISTS {obsolete} CASCADE;")

        # Prune django_migrations
        cursor.execute("""
            DELETE FROM django_migrations 
            WHERE app = 'api' AND name NOT IN (
                '0001_initial',
                '0002_alter_financialtransaction_diner_and_more',
                '0003_tokenallocationpreset_diner_type_and_more'
            );
        """)
        print("[OK] django_migrations pruned.")

    print("Cafeteria schema alignment complete!")

if __name__ == '__main__':
    align_schema()
