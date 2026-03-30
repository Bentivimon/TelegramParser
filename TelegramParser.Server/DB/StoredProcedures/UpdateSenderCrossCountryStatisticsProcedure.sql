CREATE OR REPLACE FUNCTION update_sender_cross_country_statistics()
RETURNS void AS $$
BEGIN
    INSERT INTO "SenderCrossCountryStatistics" ("SenderId", "UaCommentsCount", "RuCommentsCount")
    SELECT
        c."SenderId",
        COUNT(*) FILTER (WHERE c."Country" = 'UK') AS "UaCommentsCount",
        COUNT(*) FILTER (WHERE c."Country" = 'RU') AS "RuCommentsCount"
    FROM "Comments" c
    WHERE c."Country" IN ('UK', 'RU')
    GROUP BY c."SenderId"
    HAVING COUNT(*) FILTER (WHERE c."Country" = 'UK') > 0
       AND COUNT(*) FILTER (WHERE c."Country" = 'RU') > 0
    ON CONFLICT ("SenderId")
    DO UPDATE SET
        "UaCommentsCount" = EXCLUDED."UaCommentsCount",
        "RuCommentsCount" = EXCLUDED."RuCommentsCount";
END;
$$ LANGUAGE plpgsql;