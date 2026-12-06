# 0002 Governance graph stored in PostgreSQL tables

**Decision.** Store the graph as relational tables with explicit links, not in a separate graph database.

**Why.** One database to secure, back up and certify. The graph is small (hundreds to low thousands of
nodes per department) and traversals are two to four hops, which joins handle well. Row-level security
for tenants works natively.

**Revisit if.** Traversals grow deep or slow; then add the Apache AGE extension (Cypher on PostgreSQL)
before moving to Neo4j.
