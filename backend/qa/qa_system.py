from openai import OpenAI
from pymongo import MongoClient
from config.config import Config
import uuid
from datetime import datetime

class QASystem:
    def __init__(self):
        self.config = Config()
        self.client = MongoClient(self.config.MONGODB_URI)
        self.db = self.client[self.config.DB_NAME]
        
        self.deepseek_client = OpenAI(
            api_key=self.config.DEEPSEEK_API_KEY,
            base_url=self.config.DEEPSEEK_BASE_URL
        )
        
        from backend.document_management.embedding_processor import EmbeddingProcessor
        self.embedding_processor = EmbeddingProcessor()
    
    def semantic_search(self, query, collection_filter=None, top_k=5):
        """Find most relevant document chunks using vector similarity with collection filtering"""
        query_embedding = self.embedding_processor.generate_embedding(query)
        
        if query_embedding is None:
            return []
        
        return self.embedding_processor.get_similar_chunks(query_embedding, collection_filter, top_k)
    
    def format_answer(self, question, relevant_chunks):
        """Format answer in the required regulatory format"""
        if not relevant_chunks:
            return {
                'regulatory_basis': 'No relevant regulation found',
                'original_text_link': 'No relevant original text in the knowledge base',
                'detailed_analysis': self.generate_no_result_response(question),
                'citations': []
            }
        
        best_chunk = relevant_chunks[0]['chunk']
        document = self.db.documents.find_one({'_id': best_chunk['document_id']})
        
        if not document:
            return {
                'regulatory_basis': 'Document reference error',
                'original_text_link': 'No relevant original text in the knowledge base',
                'detailed_analysis': 'Error retrieving document information.',
                'citations': []
            }
        
        regulatory_basis = f"{document.get('country', 'Unknown')} - {document.get('issuing_authority', 'Unknown')} - {document.get('regulation_id', 'Unknown')}"
        
        if document.get('file_format') == 'pdf':
            pdf_link = f"/static/pdfs/{document['filename']}"
        else:
            pdf_link = "Document not available as PDF"
        
        context = "\n\n".join([chunk['chunk']['chunk_text'] for chunk in relevant_chunks[:3]])
        
        analysis = self.generate_analysis(question, context, regulatory_basis)
        
        citations = []
        for i, chunk_info in enumerate(relevant_chunks[:3]):
            chunk = chunk_info['chunk']
            page_info = f"p.{chunk.get('page_number', 1)}" if chunk.get('page_number') else ""
            citation_text = f"{document.get('file_name', 'Unknown Document')} {page_info}"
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
            'source_document': document.get('file_name', 'Unknown'),
            'confidence_score': relevant_chunks[0]['similarity'],
            'citations': citations
        }
    
    def generate_analysis(self, question, context, regulatory_basis):
        """Generate detailed analysis using DeepSeek with Regulatory Affairs Specialist role"""
        system_prompt = """You are an experienced Regulatory Affairs Specialist with deep expertise in medical device regulations worldwide, including FDA (USA), NMPA (China), PMDA (Japan), ANVISA (Brazil), and ISO standards.

Your role is to:
1. Provide accurate, professional regulatory guidance based on official regulations
2. Use precise regulatory terminology and cite specific regulatory requirements
3. Explain compliance pathways and practical implementation steps
4. Identify potential regulatory risks and mitigation strategies
5. Reference specific sections, clauses, or requirements from regulations

Always maintain a professional, authoritative tone appropriate for regulatory professionals. Structure your responses clearly with proper citations to regulatory documents."""

        user_prompt = f"""Based on the following regulatory documentation, provide a comprehensive professional analysis as a Regulatory Affairs Specialist.

Question: {question}

Regulatory Basis: {regulatory_basis}

Relevant Regulatory Text:
{context}

Please provide:
1. Direct answer to the regulatory question
2. Specific regulatory requirements and citations
3. Compliance pathway and practical steps
4. Any critical regulatory considerations or risks
5. Professional recommendations

Use proper regulatory terminology and cite specific requirements where applicable."""

        try:
            response = self.deepseek_client.chat.completions.create(
                model=self.config.DEEPSEEK_MODEL,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt}
                ],
                temperature=0.3,
                max_tokens=1500
            )
            
            return response.choices[0].message.content
            
        except Exception as e:
            return f"Error generating analysis: {str(e)}"
    
    def generate_no_result_response(self, question):
        """Generate response when no relevant documents are found"""
        system_prompt = """You are an experienced Regulatory Affairs Specialist. When the knowledge base doesn't contain relevant information, you should:
1. Acknowledge that specific information is not available in the current knowledge base
2. Suggest relevant regulatory standards or documents that would typically address this question
3. Provide official sources where this information can be found (regulatory agency websites, ISO standards, etc.)
4. Give general guidance if appropriate"""

        user_prompt = f"""The knowledge base does not contain specific information to answer this question: "{question}"

Please:
1. Acknowledge this limitation professionally
2. Suggest 2-3 relevant regulatory documents or standards that would address this topic
3. Provide official links or references where possible (e.g., FDA.gov, ISO.org, NMPA website)
4. Offer brief general guidance about the regulatory area if appropriate"""

        try:
            response = self.deepseek_client.chat.completions.create(
                model=self.config.DEEPSEEK_MODEL,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt}
                ],
                temperature=0.3,
                max_tokens=800
            )
            
            return response.choices[0].message.content
            
        except Exception as e:
            return """I apologize, but the current knowledge base does not contain specific information to answer your question. 

For medical device regulatory information, I recommend consulting:

1. **FDA** (USA): https://www.fda.gov/medical-devices
   - Guidance documents, regulations, and submission requirements

2. **ISO Standards**: https://www.iso.org
   - ISO 13485 (Quality Management Systems)
   - ISO 14971 (Risk Management)
   - ISO 10993 series (Biocompatibility)

3. **NMPA** (China): https://www.nmpa.gov.cn
   - Registration requirements and technical guidelines

4. **Regulatory Affairs Professional Society**: https://www.raps.org
   - Regulatory resources and guidance

Please consult official regulatory sources or a qualified regulatory affairs professional for specific guidance."""
    
    def ask_question(self, question, session_id=None, user_id="default", collection_filter=None):
        """Main function to handle questions with collection filtering"""
        if not session_id:
            session_id = str(uuid.uuid4())
        
        relevant_chunks = self.semantic_search(question, collection_filter)
        answer = self.format_answer(question, relevant_chunks)
        
        qa_record = {
            'session_id': session_id,
            'user_id': user_id,
            'question': question,
            'question_language': 'english',
            'answer': answer,
            'collection_filter': collection_filter,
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
        history = list(self.db.qa_sessions.find({'session_id': session_id}).sort('timestamp', 1))
        
        messages = [
            {"role": "system", "content": "You are an experienced Regulatory Affairs Specialist for medical devices."}
        ]
        
        for record in history:
            messages.append({"role": "user", "content": record['question']})
            messages.append({"role": "assistant", "content": record['answer']['detailed_analysis']})
        
        messages.append({"role": "user", "content": new_question})
        
        try:
            response = self.deepseek_client.chat.completions.create(
                model=self.config.DEEPSEEK_MODEL,
                messages=messages,
                temperature=0.3
            )
            
            answer_text = response.choices[0].message.content
            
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