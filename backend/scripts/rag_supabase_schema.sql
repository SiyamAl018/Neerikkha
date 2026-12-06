CREATE EXTENSION IF NOT EXISTS vector WITH SCHEMA extensions;
CREATE TABLE public.rag_chunks (
    id text NOT NULL,
    collection text NOT NULL,
    content text NOT NULL,
    embedding_text text NOT NULL,
    embedding_model text NOT NULL CHECK (embedding_model = 'gemini-embedding-001'),
    metadata jsonb NOT NULL,
    embedding extensions.vector(768) NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (collection,id)
);
ALTER TABLE public.rag_chunks ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.rag_chunks FROM anon, authenticated;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.rag_chunks TO service_role;
CREATE FUNCTION public.match_rag_chunks(query_embedding extensions.vector(768),
    target_collection text, match_count integer DEFAULT 5)
RETURNS TABLE(id text, content text, metadata jsonb, similarity double precision)
LANGUAGE sql STABLE SECURITY INVOKER SET search_path = '' AS $$
    SELECT c.id, c.content, c.metadata,
        1 - (c.embedding OPERATOR(extensions.<=>) query_embedding) AS similarity
    FROM public.rag_chunks c WHERE c.collection = target_collection
    ORDER BY c.embedding OPERATOR(extensions.<=>) query_embedding
    LIMIT greatest(1, least(match_count, 20));
$$;
REVOKE ALL ON FUNCTION public.match_rag_chunks(extensions.vector, text, integer) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.match_rag_chunks(extensions.vector, text, integer) TO service_role;
