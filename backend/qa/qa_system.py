from openai import OpenAI
from pymongo import MongoClient
from config.config import Config
import uuid
from datetime import datetime
import numpy as np

class QASystem:
    def __init__(self):
        self.config = Config()
        self.client = MongoClient(self.config.MONGODB_URI)
        self.db = self.client[self.config.DB_NAME]
        
        # Initialize DeepSeek client
        self.deepseek_client = OpenAI(
            api_key=self.config.DEEPSEEK_API_KEY,
            base_url=self.config.DEEPSEEK_BASE_URL
        )
        
        # Initialize embedding processor for semantic search
        from backend.document_management.embedding_processor import EmbeddingProcessor
        self.embedding_processor = EmbeddingProcessor()
    
    def semantic_search(self, query, collection_filter=None, top_k=5):
        """Find most relevant document chunks using vector similarity with collection filtering"""
        query_embedding = self.embedding_processor.generate_embedding(query)
        
        if query_embedding is None:
            return []
        
        # 使用 embedding_processor 的新方法进行相似性搜索
        return self.embedding_processor.get_similar_chunks(query_embedding, collection_filter, top_k)
    
    # 修改 format_answer 方法以使用页面信息
    def format_answer(self, question, relevant_chunks):
        """Format answer in the required regulatory format"""
        if not relevant_chunks:
            return {
                'regulatory_basis': 'No relevant regulation found',
                'original_text_link': 'No relevant original text in the knowledge base',
                'detailed_analysis': 'Unable to provide analysis without relevant regulatory documents.'
            }
        
        # 获取最相关的块
        best_chunk = relevant_chunks[0]['chunk']
        
        # 获取文档详情
        document = self.db.documents.find_one({'_id': best_chunk['document_id']})
        
        if not document:
            return {
                'regulatory_basis': 'Document reference error',
                'original_text_link': 'No relevant original text in the knowledge base',
                'detailed_analysis': 'Error retrieving document information.'
            }
        
        # 格式化监管依据
        regulatory_basis = f"{document.get('country', 'Unknown')} - {document.get('issuing_authority', 'Unknown')} - {document.get('regulation_id', 'Unknown')}"
        
        # 创建PDF链接
        if document.get('file_format') == 'pdf':
            pdf_link = f"/static/pdfs/{document['filename']}"
        else:
            pdf_link = "Document not available as PDF"
        
        # 收集前几个块的内容作为上下文
        context = "\n\n".join([chunk['chunk']['chunk_text'] for chunk in relevant_chunks[:3]])
        
        # 使用DeepSeek生成详细分析
        analysis = self.generate_analysis(question, context, regulatory_basis)
        
        # 构建引用信息（包含页面号）
        citations = []
        for i, chunk_info in enumerate(relevant_chunks[:3]):
            chunk = chunk_info['chunk']
            page_info = f"p.{chunk.get('page_number', 1)}" if chunk.get('page_number') else ""
            citation_text = f"{document.get('original_name', 'Unknown Document')} {page_info}"
            citations.append({
                'text': citation_text,
                'page': chunk.get('page_number', 1),
                'document_id': str(document['_id']),
                'similarity': chunk_info['similarity']
            })
        
        return {
            'regulatory_basis': regulatory_basis,
            'original_text_link': pdf_link,
            'original_text_excerpt': best_chunk['chunk_text'][:500] + "...",
            'detailed_analysis': analysis,
            'source_document': document.get('original_name', 'Unknown'),
            'confidence_score': relevant_chunks[0]['similarity'],
            'citations': citations  # 新增：引用列表
        }
    
    def ask_question(self, question, session_id=None, user_id="default", collection_filter=None):
        """Main function to handle questions with collection filtering"""
        if not session_id:
            session_id = str(uuid.uuid4())
        
        # Perform semantic search with collection filter
        relevant_chunks = self.semantic_search(question, collection_filter)
        
        # Format answer
        answer = self.format_answer(question, relevant_chunks)
        
        # Save to database
        qa_record = {
            'session_id': session_id,
            'user_id': user_id,
            'question': question,
            'question_language': 'english',
            'answer': answer,
            'collection_filter': collection_filter,  # 保存使用的集合过滤
            'timestamp': datetime.now(),
            'confidence_score': answer.get('confidence_score', 0)
        }
        
        self.db.qa_sessions.insert_one(qa_record)
        
        return {
            'session_id': session_id,
            'answer': answer
        }
            
    def format_answer(self, question, relevant_chunks):
        """Format answer in the required regulatory format"""
        if not relevant_chunks:
            return {
                'regulatory_basis': 'No relevant regulation found',
                'original_text_link': 'No relevant original text in the knowledge base',
                'detailed_analysis': 'Unable to provide analysis without relevant regulatory documents.'
            }
        
        # Get the most relevant chunk
        best_chunk = relevant_chunks[0]['chunk']
        
        # Get document details
        document = self.db.documents.find_one({'_id': best_chunk['document_id']})
        
        if not document:
            return {
                'regulatory_basis': 'Document reference error',
                'original_text_link': 'No relevant original text in the knowledge base',
                'detailed_analysis': 'Error retrieving document information.'
            }
        
        # Format regulatory basis
        regulatory_basis = f"{document['country']} - {document['issuing_authority']} - {document['regulation_id']}"
        
        # Create PDF link
        if document['file_format'] == 'pdf':
            pdf_link = f"/static/pdfs/{document['filename']}"
        else:
            pdf_link = "Document not available as PDF"
        
        # Collect context from top chunks
        context = "\n\n".join([chunk['chunk']['chunk_text'] for chunk in relevant_chunks[:3]])
        
        # Generate detailed analysis using DeepSeek
        analysis = self.generate_analysis(question, context, regulatory_basis)
        
        return {
            'regulatory_basis': regulatory_basis,
            'original_text_link': pdf_link,
            'original_text_excerpt': best_chunk['chunk_text'][:500] + "...",
            'detailed_analysis': analysis,
            'source_document': document['original_name'],
            'confidence_score': relevant_chunks[0]['similarity']
        }
    
    def generate_analysis(self, question, context, regulatory_basis):
        """Generate detailed analysis using DeepSeek"""
        system_prompt = """You are a professional medical device regulatory engineer with extensive knowledge of international medical device regulations. 

Your responses should:
1. Use professional medical device regulatory terminology
2. Provide accurate and detailed regulatory interpretations
3. Reference specific regulatory requirements
4. Be clear and practical for regulatory professionals

Always maintain a professional, authoritative tone appropriate for regulatory compliance work."""

        user_prompt = f"""Based on the following regulatory context, please provide a detailed professional analysis for the question.

Question: {question}

Regulatory Basis: {regulatory_basis}

Regulatory Context:
{context}

Please provide a comprehensive analysis that:
1. Directly answers the question
2. Explains the regulatory requirements
3. Provides practical implications
4. Uses appropriate regulatory terminology"""

        try:
            response = self.deepseek_client.chat.completions.create(
                model=self.config.DEEPSEEK_MODEL,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt}
                ],
                temperature=0.3,
                max_tokens=1000
            )
            
            return response.choices[0].message.content
            
        except Exception as e:
            return f"Error generating analysis: {str(e)}"
    
    def ask_question(self, question, session_id=None, user_id="default"):
        """Main function to handle questions"""
        if not session_id:
            session_id = str(uuid.uuid4())
        
        # Perform semantic search
        relevant_chunks = self.semantic_search(question)
        
        # Format answer
        answer = self.format_answer(question, relevant_chunks)
        
        # Save to database
        qa_record = {
            'session_id': session_id,
            'user_id': user_id,
            'question': question,
            'question_language': 'english',  # Can be detected
            'answer': answer,
            'timestamp': datetime.now(),
            'confidence_score': answer.get('confidence_score', 0)
        }
        
        self.db.qa_sessions.insert_one(qa_record)
        
        return {
            'session_id': session_id,
            'answer': answer
        }
    
    def multi_round_conversation(self, session_id, new_question):
        """Handle multi-round conversations"""
        # Get conversation history
        history = list(self.db.qa_sessions.find({'session_id': session_id}).sort('timestamp', 1))
        
        # Build messages for DeepSeek
        messages = [
            {"role": "system", "content": "You are a professional medical device regulatory engineer."}
        ]
        
        for record in history:
            messages.append({"role": "user", "content": record['question']})
            messages.append({"role": "assistant", "content": record['answer']['detailed_analysis']})
        
        # Add new question
        messages.append({"role": "user", "content": new_question})
        
        # Get response from DeepSeek
        try:
            response = self.deepseek_client.chat.completions.create(
                model=self.config.DEEPSEEK_MODEL,
                messages=messages,
                temperature=0.3
            )
            
            answer_text = response.choices[0].message.content
            
            # Save to database
            qa_record = {
                'session_id': session_id,
                'user_id': 'default',
                'question': new_question,
                'answer': {'detailed_analysis': answer_text},
                'timestamp': datetime.now()
            }
            
            self.db.qa_sessions.insert_one(qa_record)
            
            return {'session_id': session_id, 'answer': answer_text}
            
        except Exception as e:
            return {'error': str(e)}