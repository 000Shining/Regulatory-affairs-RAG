from pymongo import MongoClient, ASCENDING, TEXT
from datetime import datetime

class DatabaseInitializer:
    def __init__(self):
        self.client = MongoClient('mongodb://zsl:zsl201115@localhost:27017/medical_regulatory_kb')
        self.db = self.client['medical_regulatory_kb']
    
    def create_collections(self):
        """Create all necessary collections with indexes"""
        
        # 1. Documents Collection
        if 'documents' not in self.db.list_collection_names():
            self.db.create_collection('documents')
        
        documents = self.db.documents
        documents.create_index([('filename', ASCENDING)], unique=True)
        documents.create_index([('country', ASCENDING)])
        documents.create_index([('document_type', ASCENDING)])
        documents.create_index([('language', ASCENDING)])
        documents.create_index([('regulation_id', ASCENDING)])
        documents.create_index([('content_text', TEXT)])
        
        # 2. Document Chunks Collection (for vector embeddings)
        if 'document_chunks' not in self.db.list_collection_names():
            self.db.create_collection('document_chunks')
        
        chunks = self.db.document_chunks
        chunks.create_index([('document_id', ASCENDING)])
        chunks.create_index([('language', ASCENDING)])
        
        # 3. QA Sessions Collection
        if 'qa_sessions' not in self.db.list_collection_names():
            self.db.create_collection('qa_sessions')
        
        qa_sessions = self.db.qa_sessions
        qa_sessions.create_index([('session_id', ASCENDING)])
        qa_sessions.create_index([('user_id', ASCENDING)])
        qa_sessions.create_index([('timestamp', ASCENDING)])
        
        print("✓ Database collections created successfully!")
    
    def verify_setup(self):
        """Verify database setup"""
        collections = self.db.list_collection_names()
        print(f"\nAvailable collections: {collections}")
        
        for collection_name in collections:
            indexes = self.db[collection_name].index_information()
            print(f"\n{collection_name} indexes: {list(indexes.keys())}")

if __name__ == "__main__":
    initializer = DatabaseInitializer()
    initializer.create_collections()
    initializer.verify_setup()