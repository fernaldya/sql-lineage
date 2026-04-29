CREATE OR REPLACE PROCEDURE dim.load_dim_customer AS
BEGIN
    MERGE INTO dim.dim_customer tgt
    USING (
        SELECT
            s.customer_id,
            s.customer_name,
            s.email,
            s.city,
            s.country_code,
            g.region,
            g.continent,
            s.created_date
        FROM dsb.stg.stg_customer s
        JOIN ref.geo_country_mapping g ON s.country_code = g.country_code
        WHERE s.customer_id IS NOT NULL
    ) src
    ON (tgt.customer_id = src.customer_id)
    WHEN MATCHED THEN
        UPDATE SET
            tgt.customer_name = src.customer_name,
            tgt.email         = src.email,
            tgt.city          = src.city,
            tgt.country_code  = src.country_code,
            tgt.region        = src.region,
            tgt.continent     = src.continent
    WHEN NOT MATCHED THEN
        INSERT (customer_id, customer_name, email, city, country_code, region, continent, created_date)
        VALUES (src.customer_id, src.customer_name, src.email, src.city,
                src.country_code, src.region, src.continent, src.created_date);

    COMMIT;
EXCEPTION
    WHEN OTHERS THEN
        ROLLBACK;
        RAISE;
END load_dim_customer;
/
