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
            
            # 删除旧的文档块（如果存在）
            self.db.document_chunks.delete_many({'document_id': doc_id})
            
            # Chunk the content
            chunks = self.chunk_text(document['content_text'])
            
            # Process each chunk
            for idx, chunk in enumerate(chunks):
                embedding = self.generate_embedding(chunk)
                
                if embedding is not None:
                    # 提取页面信息（针对PDF）
                    page_number = self._extract_page_number(chunk, idx, document.get('page_count', 1))
                    
                    chunk_data = {
                        'document_id': doc_id,
                        'chunk_index': idx,
                        'chunk_text': chunk,
                        'embedding': embedding.tolist() if isinstance(embedding, np.ndarray) else embedding,
                        'language': document['language'],
                        'page_number': page_number,  # 新增：页面号
                        'collection': document.get('collection'),  # 新增：集合字段
                        'tags': document.get('tags', []),  # 新增：标签字段
                        'metadata': {
                            'country': document['country'],
                            'regulation_id': document.get('regulation_id', ''),
                            'document_type': document.get('document_type', ''),
                            'issuing_authority': document.get('issuing_authority', ''),
                            'document_name': document.get('original_name', '')
                        }
                    }
                    
                    self.db.document_chunks.insert_one(chunk_data)
            
            # 更新文档处理状态
            self.db.documents.update_one(
                {'_id': doc_id},
                {'$set': {'embedding_status': 'completed', 'last_updated': datetime.now()}}
            )
            
            return {'status': 'success', 'chunks_created': len(chunks)}
            
        except Exception as e:
            # 更新文档处理状态为错误
            self.db.documents.update_one(
                {'_id': doc_id},
                {'$set': {'embedding_status': 'error', 'error_message': str(e)}}
            )
            return {'status': 'error', 'message': str(e)}
    
    def _extract_page_number(self, chunk_text, chunk_index, total_pages):
        """从文本块中提取页面号"""
        try:
            # 查找页面标记（如 "--- Page X ---"）
            page_match = re.search(r'---\s*Page\s*(\d+)', chunk_text)
            if page_match:
                return int(page_match.group(1))
            
            # 如果没有找到页面标记，根据块索引估算
            if total_pages > 1:
                # 简单估算：假设块均匀分布在页面中
                estimated_page = min((chunk_index * total_pages) // max(1, len(chunk_text.split()) // 500) + 1, total_pages)
                return estimated_page
            
            return 1
        except:
            return 1
    
    def get_similar_chunks(self, query_embedding, collection_filter=None, top_k=5):
        """直接查询相似的文本块（用于QA系统）"""
        try:
            # 构建查询条件
            query_conditions = {}
            if collection_filter and collection_filter != 'ALL DOCS':
                query_conditions['collection'] = collection_filter
            
            # 获取所有相关块
            relevant_chunks = list(self.db.document_chunks.find(query_conditions))
            
            if not relevant_chunks:
                return []
            
            # 计算余弦相似度
            similarities = []
            for chunk in relevant_chunks:
                chunk_embedding = np.array(chunk['embedding'])
                query_emb = np.array(query_embedding)
                
                # 余弦相似度
                similarity = np.dot(query_emb, chunk_embedding) / (
                    np.linalg.norm(query_emb) * np.linalg.norm(chunk_embedding)
                )
                
                similarities.append({
                    'chunk': chunk,
                    'similarity': similarity
                })
            
            # 按相似度排序
            similarities.sort(key=lambda x: x['similarity'], reverse=True)
            
            return similarities[:top_k]
            
        except Exception as e:
            print(f"Error in get_similar_chunks: {e}")
            return []