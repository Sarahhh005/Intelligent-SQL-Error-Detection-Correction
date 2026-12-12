/**
 * The API's built-in demo schema (SCHEMA_DDL in src/sql_agent/agent.py), used when the
 * request has no schema_id. The API has no endpoint exposing it, so it is mirrored here
 * for display only; keep it in sync with the backend.
 */
export const DEMO_SCHEMA_TABLES: Record<string, string[]> = {
  customers: ["id", "name", "email", "city"],
  orders: ["id", "customer_id", "total_amount", "order_date", "status"],
  employees: ["id", "name", "salary", "department_id"],
};

export const DEMO_QUERY = `-- Try the demo: this query has a GROUP BY problem.
SELECT name, salary
FROM employees
WHERE department_id = 10
GROUP BY name;
`;
