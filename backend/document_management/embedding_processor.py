from modelscope.pipelines import pipeline
from modelscope.utils.constant import Tasks
import numpy as np
from pymongo import MongoClient
from config.config import Config
import re

class EmbeddingProcessor:
    def __init__(self):
        self.config = Config()
        self.client = MongoClient(self.config.MONGODB_URI)
        self.db = self.client[self.config.DB_NAME]
        
        # Initialize ModelScope embedding pipeline
        self.embedding_pipeline = pipeline(
            Tasks.sentence_embedding,
            model=self.config.EMBEDDING_MODEL
        )
    
    def chunk_text(self, text, chunk_size=500, overlap=50):
        """Split text into overlapping chunks"""
        words = text.split()
        chunks = []
        
        for i in range(0, len(words), chunk_size - overlap):
            chunk = ' '.join(words[i:i + chunk_size])
            if len(chunk.strip()) > 0:
                chunks.append(chunk)
        
        return chunks
    
    def generate_embedding(self, text):
        """Generate embedding vector for text"""
        try:
            result = self.embedding_pipeline(input=text)
            return result['text_embedding']
        except Exception as e:
            print(f"Error generating embedding: {e}")
            return None
    
    def process_document(self, doc_id):
        """Process document: chunk and create embeddings"""
        try:
            # Get document from database
            document = self.db.documents.find_one({'_id': doc_id})
            if not document:
                return {'status': 'error', 'message': 'Document not found'}
            
            # Chunk the content
            chunks = self.chunk_text(document['content_text'])
            
            # Process each chunk
            for idx, chunk in enumerate(chunks):
                embedding = self.generate_embedding(chunk)
                
                if embedding is not None:
                    chunk_data = {
                        'document_id': doc_id,
                        'chunk_index': idx,
                        'chunk_text': chunk,
                        'embedding': embedding.tolist() if isinstance(embedding, np.ndarray) else embedding,
                        'language': document['language'],
                        'metadata': {
                            'country': document['country'],
                            'regulation_id': document['regulation_id'],
                            'document_type': document['document_type']
                        }
                    }
                    
                    self.db.document_chunks.insert_one(chunk_data)
            
            return {'status': 'success', 'chunks_created': len(chunks)}
            
        except Exception as e:
            return {'status': 'error', 'message': str(e)}