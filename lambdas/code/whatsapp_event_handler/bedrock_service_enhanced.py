import boto3
import json
import base64
import os
import cv2
import numpy as np
from typing import Optional, Dict, Any, List
import logging
import tempfile

logger = logging.getLogger(__name__)

class BedrockServiceEnhanced:
    def __init__(self):
        self.bedrock_runtime = boto3.client('bedrock-runtime', region_name='us-east-1')
        self.textract = boto3.client('textract', region_name='us-east-1')
        self.rekognition = boto3.client('rekognition', region_name='us-east-1')
        self.s3 = boto3.client('s3', region_name='us-east-1')
        
        # Usar Claude 3.5 Sonnet
        self.text_model_id = 'anthropic.claude-3-5-sonnet-20240620-v1:0'
        self.vision_model_id = 'anthropic.claude-3-5-sonnet-20240620-v1:0'
        
        # Bucket S3 para armazenar frames de vídeo temporariamente
        self.bucket_name = os.environ.get('BUCKET_NAME')
        
    def process_message(self, message_text: str, attachment: Optional[Dict] = None, phone_number: str = "") -> Dict[str, Any]:
        """
        Processa mensagem com Bedrock baseado no tipo de conteúdo
        """
        try:
            # Verificar se cliente quer falar com agente
            if self._wants_human_agent(message_text):
                return {
                    'should_forward_to_connect': True,
                    'bedrock_response': "Entendi que você gostaria de falar com um de nossos agentes. Vou conectá-lo agora! 👥"
                }
            
            if attachment:
                mime_type = attachment.get('mime_type', '').lower()
                
                if mime_type.startswith('image/'):
                    return self._process_image(message_text, attachment, phone_number)
                elif mime_type.startswith('video/'):
                    return self._process_video(message_text, attachment, phone_number)
                elif mime_type.startswith('audio/'):
                    return self._process_audio(message_text, attachment, phone_number)
                elif mime_type == 'application/pdf':
                    return self._process_pdf(message_text, attachment, phone_number)
                else:
                    return self._process_text_only(message_text, phone_number)
            else:
                return self._process_text_only(message_text, phone_number)
                
        except Exception as e:
            logger.error(f"Erro ao processar mensagem com Bedrock: {str(e)}")
            return {
                'should_forward_to_connect': True,
                'bedrock_response': None,
                'error': str(e)
            }
    
    def _wants_human_agent(self, message_text: str) -> bool:
        """Detecta se cliente quer falar com agente humano"""
        if not message_text:
            return False
            
        agent_keywords = [
            'falar com agente', 'quero agente', 'atendente', 'operador',
            'falar com alguém', 'pessoa real', 'humano', 'gerente',
            'supervisor', 'responsável', 'não quero bot', 'sair do bot',
            'talk to agent', 'human agent', 'speak to someone'
        ]
        
        message_lower = message_text.lower()
        return any(keyword in message_lower for keyword in agent_keywords)
    
    def _process_text_only(self, message_text: str, phone_number: str) -> Dict[str, Any]:
        """Processa apenas texto com Claude 3.5 Sonnet"""
        try:
            prompt = f"""
            Você é um assistente de atendimento ao cliente inteligente e prestativo. 
            Analise a mensagem do cliente e forneça uma resposta útil e completa.
            
            Seja cordial, profissional e tente resolver a dúvida do cliente.
            Se for uma pergunta muito específica sobre políticas internas, produtos específicos 
            ou situações que requerem acesso a sistemas internos, responda: "ENCAMINHAR_PARA_AGENTE"
            
            Mensagem do cliente: {message_text}
            
            Resposta:
            """
            
            response = self._call_bedrock_text(prompt)
            
            if "ENCAMINHAR_PARA_AGENTE" in response:
                return {
                    'should_forward_to_connect': True,
                    'bedrock_response': "Vou conectá-lo com um de nossos especialistas que poderá ajudá-lo melhor com essa questão! 👥"
                }
            else:
                return {
                    'should_forward_to_connect': False,
                    'bedrock_response': response
                }
                
        except Exception as e:
            logger.error(f"Erro ao processar texto: {str(e)}")
            return {'should_forward_to_connect': True, 'bedrock_response': None}
    
    def _process_image(self, message_text: str, attachment: Dict, phone_number: str) -> Dict[str, Any]:
        """Processa imagem com Rekognition + Bedrock Vision"""
        try:
            image_content = attachment.get('content')
            if not image_content:
                return {'should_forward_to_connect': True, 'bedrock_response': None}
            
            # Decodificar base64 se necessário
            if isinstance(image_content, str):
                image_bytes = base64.b64decode(image_content)
            else:
                image_bytes = image_content
            
            # Usar Rekognition para análise inicial
            rekognition_analysis = self._analyze_image_with_rekognition(image_bytes)
            
            prompt = f"""
            Analise esta imagem enviada pelo cliente junto com a mensagem: "{message_text}"
            
            Análise técnica da imagem (Rekognition):
            {rekognition_analysis}
            
            Com base na imagem e no contexto da mensagem, forneça uma resposta útil e detalhada.
            Se for um problema técnico complexo, documento oficial ou algo que requer análise especializada, 
            responda: "ENCAMINHAR_PARA_AGENTE"
            
            Resposta:
            """
            
            response = self._call_bedrock_vision(prompt, image_bytes)
            
            if "ENCAMINHAR_PARA_AGENTE" in response:
                return {
                    'should_forward_to_connect': True,
                    'bedrock_response': "Analisei sua imagem e vou conectá-lo com um especialista que poderá ajudá-lo melhor! 📸👥"
                }
            else:
                return {
                    'should_forward_to_connect': False,
                    'bedrock_response': f"📸 {response}"
                }
                
        except Exception as e:
            logger.error(f"Erro ao processar imagem: {str(e)}")
            return {'should_forward_to_connect': True, 'bedrock_response': None}
    
    def _process_video(self, message_text: str, attachment: Dict, phone_number: str) -> Dict[str, Any]:
        """Processa vídeo extraindo frames para análise"""
        try:
            video_content = attachment.get('content')
            if not video_content:
                return {'should_forward_to_connect': True, 'bedrock_response': None}
            
            # Decodificar vídeo
            if isinstance(video_content, str):
                video_bytes = base64.b64decode(video_content)
            else:
                video_bytes = video_content
            
            # Extrair frames do vídeo
            frames = self._extract_video_frames(video_bytes)
            
            if not frames:
                return {
                    'should_forward_to_connect': True,
                    'bedrock_response': "Recebi seu vídeo, mas não consegui processá-lo. Vou conectá-lo com um agente! 🎥👥"
                }
            
            # Analisar o primeiro frame com Bedrock Vision
            frame_analysis = self._analyze_video_frame(frames[0], message_text)
            
            prompt = f"""
            Analise este vídeo enviado pelo cliente junto com a mensagem: "{message_text}"
            
            Análise do frame principal do vídeo:
            {frame_analysis}
            
            Com base no conteúdo visual do vídeo, forneça uma resposta útil.
            Se for um problema técnico complexo ou demonstração que requer análise detalhada,
            responda: "ENCAMINHAR_PARA_AGENTE"
            
            Resposta:
            """
            
            response = self._call_bedrock_text(prompt)
            
            if "ENCAMINHAR_PARA_AGENTE" in response:
                return {
                    'should_forward_to_connect': True,
                    'bedrock_response': "Analisei seu vídeo e vou conectá-lo com um especialista para uma análise mais detalhada! 🎥👥"
                }
            else:
                return {
                    'should_forward_to_connect': False,
                    'bedrock_response': f"🎥 {response}"
                }
                
        except Exception as e:
            logger.error(f"Erro ao processar vídeo: {str(e)}")
            return {
                'should_forward_to_connect': True, 
                'bedrock_response': "Recebi seu vídeo. Vou conectá-lo com um agente que poderá analisá-lo adequadamente! 🎥👥"
            }
    
    def _process_audio(self, message_text: str, attachment: Dict, phone_number: str) -> Dict[str, Any]:
        """Processa áudio usando transcrição + análise Bedrock"""
        try:
            transcription = attachment.get('transcription', message_text)
            
            # Verificar se cliente quer agente na transcrição
            if self._wants_human_agent(transcription):
                return {
                    'should_forward_to_connect': True,
                    'bedrock_response': "Ouvi que você gostaria de falar com um agente. Vou conectá-lo agora! 🔊👥"
                }
            
            prompt = f"""
            Analise esta mensagem de áudio transcrita do cliente: "{transcription}"
            Mensagem adicional: "{message_text}"
            
            Forneça uma resposta útil e empática baseada no conteúdo da mensagem de áudio.
            Se for algo complexo que requer análise especializada, 
            responda: "ENCAMINHAR_PARA_AGENTE"
            
            Resposta:
            """
            
            response = self._call_bedrock_text(prompt)
            
            if "ENCAMINHAR_PARA_AGENTE" in response:
                return {
                    'should_forward_to_connect': True,
                    'bedrock_response': "Ouvi sua mensagem e vou conectá-lo com um especialista! 🔊👥"
                }
            else:
                return {
                    'should_forward_to_connect': False,
                    'bedrock_response': f"🔊 {response}"
                }
                
        except Exception as e:
            logger.error(f"Erro ao processar áudio: {str(e)}")
            return {'should_forward_to_connect': True, 'bedrock_response': None}
    
    def _process_pdf(self, message_text: str, attachment: Dict, phone_number: str) -> Dict[str, Any]:
        """Processa PDF usando Textract + Bedrock"""
        try:
            pdf_content = attachment.get('content')
            if not pdf_content:
                return {'should_forward_to_connect': True, 'bedrock_response': None}
            
            # Decodificar PDF
            if isinstance(pdf_content, str):
                pdf_bytes = base64.b64decode(pdf_content)
            else:
                pdf_bytes = pdf_content
            
            # Usar Textract para extrair texto
            textract_response = self.textract.detect_document_text(
                Document={'Bytes': pdf_bytes}
            )
            
            # Extrair texto dos blocos
            extracted_text = ""
            for block in textract_response.get('Blocks', []):
                if block['BlockType'] == 'LINE':
                    extracted_text += block['Text'] + "\n"
            
            prompt = f"""
            O cliente enviou um documento PDF junto com a mensagem: "{message_text}"
            
            Conteúdo extraído do PDF:
            {extracted_text[:3000]}  # Limitar tokens
            
            Analise o documento e forneça uma resposta útil baseada no conteúdo.
            Se for um documento oficial, contrato, ou algo que requer análise jurídica/especializada,
            responda: "ENCAMINHAR_PARA_AGENTE"
            
            Resposta:
            """
            
            response = self._call_bedrock_text(prompt)
            
            if "ENCAMINHAR_PARA_AGENTE" in response:
                return {
                    'should_forward_to_connect': True,
                    'bedrock_response': "Analisei seu documento e vou conectá-lo com um especialista para uma análise mais detalhada! 📄👥"
                }
            else:
                return {
                    'should_forward_to_connect': False,
                    'bedrock_response': f"📄 {response}"
                }
                
        except Exception as e:
            logger.error(f"Erro ao processar PDF: {str(e)}")
            return {'should_forward_to_connect': True, 'bedrock_response': None}
    
    def _analyze_image_with_rekognition(self, image_bytes: bytes) -> str:
        """Analisa imagem com Rekognition"""
        try:
            # Detectar labels
            labels_response = self.rekognition.detect_labels(
                Image={'Bytes': image_bytes},
                MaxLabels=10,
                MinConfidence=70
            )
            
            # Detectar texto
            text_response = self.rekognition.detect_text(
                Image={'Bytes': image_bytes}
            )
            
            analysis = "Elementos detectados na imagem:\n"
            
            # Labels
            if labels_response.get('Labels'):
                analysis += "Objetos/Cenas: "
                labels = [label['Name'] for label in labels_response['Labels'][:5]]
                analysis += ", ".join(labels) + "\n"
            
            # Texto
            if text_response.get('TextDetections'):
                detected_texts = [text['DetectedText'] for text in text_response['TextDetections'] 
                                if text['Type'] == 'LINE']
                if detected_texts:
                    analysis += f"Texto detectado: {' '.join(detected_texts[:3])}\n"
            
            return analysis
            
        except Exception as e:
            logger.error(f"Erro no Rekognition: {str(e)}")
            return "Análise técnica não disponível"
    
    def _extract_video_frames(self, video_bytes: bytes, max_frames: int = 3) -> List[bytes]:
        """Extrai frames do vídeo para análise"""
        try:
            # Salvar vídeo temporariamente
            with tempfile.NamedTemporaryFile(suffix='.mp4', delete=False) as temp_video:
                temp_video.write(video_bytes)
                temp_video_path = temp_video.name
            
            # Usar OpenCV para extrair frames
            cap = cv2.VideoCapture(temp_video_path)
            frames = []
            
            total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
            frame_interval = max(1, total_frames // max_frames)
            
            frame_count = 0
            while cap.isOpened() and len(frames) < max_frames:
                ret, frame = cap.read()
                if not ret:
                    break
                
                if frame_count % frame_interval == 0:
                    # Converter frame para bytes
                    _, buffer = cv2.imencode('.jpg', frame)
                    frame_bytes = buffer.tobytes()
                    frames.append(frame_bytes)
                
                frame_count += 1
            
            cap.release()
            os.unlink(temp_video_path)  # Limpar arquivo temporário
            
            return frames
            
        except Exception as e:
            logger.error(f"Erro ao extrair frames: {str(e)}")
            return []
    
    def _analyze_video_frame(self, frame_bytes: bytes, message_text: str) -> str:
        """Analisa frame do vídeo com Bedrock Vision"""
        try:
            prompt = f"""
            Analise este frame de um vídeo enviado pelo cliente.
            Mensagem do cliente: "{message_text}"
            
            Descreva o que você vê neste frame do vídeo de forma concisa.
            """
            
            return self._call_bedrock_vision(prompt, frame_bytes)
            
        except Exception as e:
            logger.error(f"Erro ao analisar frame: {str(e)}")
            return "Não foi possível analisar o conteúdo do vídeo"
    
    def _call_bedrock_text(self, prompt: str) -> str:
        """Chama Claude 3.5 Sonnet para processamento de texto"""
        try:
            body = {
                "anthropic_version": "bedrock-2023-05-31",
                "max_tokens": 1000,
                "messages": [
                    {
                        "role": "user",
                        "content": prompt
                    }
                ]
            }
            
            response = self.bedrock_runtime.invoke_model(
                modelId=self.text_model_id,
                body=json.dumps(body)
            )
            
            response_body = json.loads(response['body'].read())
            return response_body['content'][0]['text']
            
        except Exception as e:
            logger.error(f"Erro ao chamar Bedrock texto: {str(e)}")
            raise e
    
    def _call_bedrock_vision(self, prompt: str, image_bytes: bytes) -> str:
        """Chama Claude 3.5 Sonnet para processamento de imagem"""
        try:
            # Codificar imagem em base64
            image_base64 = base64.b64encode(image_bytes).decode('utf-8')
            
            body = {
                "anthropic_version": "bedrock-2023-05-31",
                "max_tokens": 1000,
                "messages": [
                    {
                        "role": "user",
                        "content": [
                            {
                                "type": "text",
                                "text": prompt
                            },
                            {
                                "type": "image",
                                "source": {
                                    "type": "base64",
                                    "media_type": "image/jpeg",
                                    "data": image_base64
                                }
                            }
                        ]
                    }
                ]
            }
            
            response = self.bedrock_runtime.invoke_model(
                modelId=self.vision_model_id,
                body=json.dumps(body)
            )
            
            response_body = json.loads(response['body'].read())
            return response_body['content'][0]['text']
            
        except Exception as e:
            logger.error(f"Erro ao chamar Bedrock vision: {str(e)}")
            raise e
