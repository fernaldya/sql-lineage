CREATE OR REPLACE PROCEDURE stg.load_stg_customer AS
BEGIN
    EXECUTE IMMEDIATE 'TRUNCATE TABLE stg.stg_customer';

    INSERT INTO stg.stg_customer (
        customer_id,
        customer_name,
        email,
        phone,
        city,
        country_code,
        created_date,
        updated_date
    )
    SELECT
        c.id,
        c.full_name,
        c.email,
        c.phone_number,
        a.city,
        a.country_code,
        c.created_at,
        c.updated_at
    FROM src.crm_customers c
    JOIN src.crm_addresses a ON c.id = a.customer_id
    WHERE c.is_deleted = 0
      AND c.created_at >= DATE '2020-01-01';

    COMMIT;
EXCEPTION
    WHEN OTHERS THEN
        ROLLBACK;
        RAISE;
END load_stg_customer;
/
