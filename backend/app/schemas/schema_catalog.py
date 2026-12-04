from pydantic import BaseModel, Field


class SyncResultOut(BaseModel):
    tables: int
    columns: int
    relations: int
    changed: bool  # False when the structure matches the previous sync
    indexed: bool = False  # embeddings for semantic retrieval are up to date


class ColumnOut(BaseModel):
    name: str
    type: str
    nullable: bool
    is_primary_key: bool
    description: str | None


class TableOut(BaseModel):
    name: str
    # Serialized as "schema"; a field literally named `schema` would shadow a BaseModel attribute.
    schema_name: str = Field(serialization_alias="schema")
    row_estimate: int | None
    description: str | None
    columns: list[ColumnOut]


class RelationOut(BaseModel):
    constraint_name: str
    from_schema: str
    from_table: str
    from_column: str
    to_schema: str
    to_table: str
    to_column: str


class SchemaOut(BaseModel):
    tables: list[TableOut]
    relations: list[RelationOut]
