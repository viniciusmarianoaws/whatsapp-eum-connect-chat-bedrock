import boto3
import json
import base64
import os
from typing import Optional, Dict, Any, List
import logging

logger = logging.getLogger(__name__)

class BedrockService:
    def __init__(self):
        bedrock_region = os.environ.get('BEDROCK_REGION', 'us-east-1')
        self.bedrock_runtime = boto3.client('bedrock-runtime', region_name=bedrock_region)
        self.textract = boto3.client('textract', region_name=bedrock_region)
        self.rekognition = boto3.client('rekognition', region_name=bedrock_region)
        
        # Usar Amazon Nova Pro (suporta texto, imagem E vídeo nativamente)
        self.text_model_id = 'amazon.nova-pro-v1:0'
        self.vision_model_id = 'amazon.nova-pro-v1:0'
        
    def process_message(self, message_text: str, attachment: Optional[Dict] = None, phone_number: str = "") -> Dict[str, Any]:
        """
        Processa mensagem com Bedrock baseado no tipo de conteúdo
        """
        try:
            logger.info(f"=== BEDROCK SERVICE DEBUG ===")
            logger.info(f"Message text: '{message_text}'")
            logger.info(f"Attachment: {attachment}")
            logger.info(f"Phone number: {phone_number}")
            
            # Verificar se cliente quer falar com agente
            if self._wants_human_agent(message_text):
                logger.info("Cliente solicitou agente humano")
                return {
                    'should_forward_to_connect': True,
                    'bedrock_response': "Entendi que você gostaria de falar com um de nossos agentes. Vou conectá-lo agora! 👥",
                    'conversation_context': f"Cliente solicitou explicitamente falar com agente humano. Mensagem: '{message_text}'"
                }
            
            if attachment:
                mime_type = attachment.get('mime_type', '').lower()
                logger.info(f"Processando attachment - MIME type: '{mime_type}'")
                
                if mime_type.startswith('image/'):
                    logger.info("→ Direcionando para _process_image")
                    return self._process_image(message_text, attachment, phone_number)
                elif mime_type.startswith('video/'):
                    logger.info("→ Direcionando para _process_video_simple")
                    return self._process_video_simple(message_text, attachment, phone_number)
                elif mime_type.startswith('audio/'):
                    logger.info("→ Direcionando para _process_audio")
                    return self._process_audio(message_text, attachment, phone_number)
                elif mime_type == 'application/pdf':
                    logger.info("→ Direcionando para _process_pdf")
                    return self._process_pdf(message_text, attachment, phone_number)
                else:
                    logger.warning(f"→ Tipo de arquivo não suportado: '{mime_type}', direcionando para texto")
                    return self._process_text_only(message_text, phone_number)
            else:
                logger.info("→ Nenhum attachment, processando apenas texto")
                return self._process_text_only(message_text, phone_number)
                
        except Exception as e:
            logger.error(f"ERRO GERAL no Bedrock Service: {str(e)}")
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
            # Pedidos diretos de agente
            'falar com agente', 'quero agente', 'atendente', 'operador',
            'falar com alguém', 'pessoa real', 'humano', 'gerente',
            'supervisor', 'responsável', 'não quero bot', 'sair do bot',
            'talk to agent', 'human agent', 'speak to someone',
            
            # Respostas de follow-up indicando que quer especialista
            'quero falar com especialista', 'gostaria de falar com especialista',
            'sim, quero especialista', 'preciso de especialista', 'especialista',
            'não esclareceu', 'não resolveu', 'ainda tenho dúvida',
            'não entendi', 'preciso de mais ajuda', 'não foi suficiente',
            'quero mais informações', 'não ficou claro'
        ]
        
        message_lower = message_text.lower()
        return any(keyword in message_lower for keyword in agent_keywords)
    
    def _process_text_only(self, message_text: str, phone_number: str) -> Dict[str, Any]:
        """Processa apenas texto com Claude 3.5 Sonnet"""
        try:
            prompt = f"""
            Você é um assistente de atendimento ao cliente inteligente e prestativo. 
            
            Responda de forma cordial e útil às perguntas dos clientes. Você pode ajudar com:
            - Cumprimentos e conversas básicas (olá, como está, bom dia, etc.)
            - Perguntas gerais sobre produtos e serviços
            - Informações básicas e orientações
            - Dúvidas simples e esclarecimentos
            - Explicações sobre diferenças entre coisas (como bola e quadrado)
            
            APENAS encaminhe para um agente humano (respondendo "ENCAMINHAR_PARA_AGENTE") se:
            - O cliente solicitar explicitamente falar com um agente
            - For uma questão muito técnica ou específica que requer acesso a sistemas internos
            - For uma reclamação formal ou problema complexo
            - For algo que você realmente não consegue resolver
            
            Mensagem do cliente: {message_text}
            
            Resposta:
            """
            
            response = self._call_bedrock_text(prompt)
            
            if "ENCAMINHAR_PARA_AGENTE" in response:
                return {
                    'should_forward_to_connect': True,
                    'bedrock_response': "Vou conectá-lo com um de nossos especialistas que poderá ajudá-lo melhor com essa questão! 👥",
                    'conversation_context': f"IA analisou a mensagem '{message_text}' e determinou que requer atendimento especializado. Resposta da IA: '{response}'"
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
                    'bedrock_response': "Analisei sua imagem e vou conectá-lo com um especialista que poderá ajudá-lo melhor! 📸👥",
                    'conversation_context': f"IA analisou imagem com mensagem '{message_text}'. Análise Rekognition: {rekognition_analysis}. IA determinou que requer especialista. Resposta: '{response}'"
                }
            else:
                return {
                    'should_forward_to_connect': False,
                    'bedrock_response': f"📸 {response}"
                }
                
        except Exception as e:
            logger.error(f"Erro ao processar imagem: {str(e)}")
            return {'should_forward_to_connect': True, 'bedrock_response': None}
    
    def _process_video_simple(self, message_text: str, attachment: Dict, phone_number: str) -> Dict[str, Any]:
        """Processa vídeo - versão simplificada sem OpenCV"""
        try:
            # Para vídeos, vamos encaminhar para agente com uma mensagem inteligente
            prompt = f"""
            O cliente enviou um vídeo junto com a mensagem: "{message_text}"
            
            Forneça uma resposta empática explicando que você recebeu o vídeo e que 
            um agente especializado irá analisá-lo adequadamente.
            
            Resposta:
            """
            
            response = self._call_bedrock_text(prompt)
            
            return {
                'should_forward_to_connect': True,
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
        """Processa PDF usando Textract + Nova Pro com resumo e follow-up"""
        try:
            logger.info(f"Iniciando processamento de PDF para {phone_number}")
            
            pdf_content = attachment.get('content')
            if not pdf_content:
                logger.error("PDF content is empty")
                return {
                    'should_forward_to_connect': True, 
                    'bedrock_response': "Não consegui acessar o conteúdo do PDF. Vou conectá-lo com um especialista! 📄👥"
                }
            
            logger.info(f"PDF content type: {type(pdf_content)}, size: {len(pdf_content) if isinstance(pdf_content, (str, bytes)) else 'unknown'}")
            
            # Decodificar PDF
            try:
                if isinstance(pdf_content, str):
                    pdf_bytes = base64.b64decode(pdf_content)
                else:
                    pdf_bytes = pdf_content
                logger.info(f"PDF decoded successfully, size: {len(pdf_bytes)} bytes")
            except Exception as decode_error:
                logger.error(f"Erro ao decodificar PDF: {str(decode_error)}")
                return {
                    'should_forward_to_connect': True, 
                    'bedrock_response': "Tive problemas para decodificar seu PDF. Vou conectá-lo com um especialista! 📄👥"
                }
            
            # Usar Textract para extrair texto
            try:
                logger.info("Chamando Textract para extrair texto do PDF")
                textract_response = self.textract.detect_document_text(
                    Document={'Bytes': pdf_bytes}
                )
                logger.info(f"Textract response received, blocks: {len(textract_response.get('Blocks', []))}")
                
                # Extrair texto dos blocos
                extracted_text = ""
                line_count = 0
                for block in textract_response.get('Blocks', []):
                    if block['BlockType'] == 'LINE':
                        extracted_text += block['Text'] + "\n"
                        line_count += 1
                
                logger.info(f"Texto extraído: {line_count} linhas, {len(extracted_text)} caracteres")
                
            except Exception as textract_error:
                logger.error(f"Erro no Textract: {str(textract_error)}")
                
                # FALLBACK: Se Textract falhar, usar Nova Pro diretamente com o PDF
                logger.info("Tentando fallback: Nova Pro direto com PDF")
                try:
                    # Converter PDF para base64 para Nova Pro
                    pdf_base64 = base64.b64encode(pdf_bytes).decode('utf-8')
                    
                    prompt = f"""
                    O cliente enviou um documento PDF junto com a mensagem: "{message_text}"
                    
                    O PDF não pôde ser processado pelo Textract (possivelmente é uma imagem escaneada ou formato especial).
                    
                    Por favor:
                    1. Analise o documento PDF diretamente
                    2. Faça um RESUMO do que conseguir identificar
                    3. Se não conseguir ler o conteúdo, explique isso ao cliente
                    4. SEMPRE termine perguntando: "Isso esclareceu sua dúvida ou você gostaria de falar com um especialista?"
                    
                    Resposta:
                    """
                    
                    # Tentar usar Nova Pro com PDF diretamente
                    body = {
                        "messages": [
                            {
                                "role": "user",
                                "content": [
                                    {
                                        "text": prompt
                                    },
                                    {
                                        "document": {
                                            "format": "pdf",
                                            "name": "documento.pdf",
                                            "source": {
                                                "bytes": pdf_base64
                                            }
                                        }
                                    }
                                ]
                            }
                        ],
                        "inferenceConfig": {
                            "max_new_tokens": 1000,
                            "temperature": 0.7
                        }
                    }
                    
                    response = self.bedrock_runtime.invoke_model(
                        modelId=self.text_model_id,
                        body=json.dumps(body)
                    )
                    
                    response_body = json.loads(response['body'].read())
                    nova_response = response_body['output']['message']['content'][0]['text']
                    
                    logger.info("Nova Pro conseguiu processar PDF diretamente")
                    return {
                        'should_forward_to_connect': False,
                        'bedrock_response': f"📄 {nova_response}",
                        'pdf_processed': True,
                        'method': 'nova_direct'
                    }
                    
                except Exception as nova_error:
                    logger.error(f"Erro no Nova Pro direto: {str(nova_error)}")
                    # Se tudo falhar, encaminhar para agente
                    return {
                        'should_forward_to_connect': True, 
                        'bedrock_response': "Tive dificuldades para processar seu PDF. Pode ser um formato especial ou protegido. Vou conectá-lo com um especialista! 📄👥"
                    }
            
            # Se chegou aqui, Textract funcionou
            if not extracted_text.strip():
                logger.warning("Nenhum texto foi extraído do PDF")
                return {
                    'should_forward_to_connect': True, 
                    'bedrock_response': "Seu PDF parece estar vazio ou não contém texto legível. Vou conectá-lo com um especialista! 📄👥"
                }
            
            # Limitar texto para não exceder tokens
            if len(extracted_text) > 8000:
                extracted_text = extracted_text[:8000] + "... [documento continua]"
                logger.info("Texto truncado para 8000 caracteres")
            
            prompt = f"""
            O cliente enviou um documento PDF junto com a mensagem: "{message_text}"
            
            Conteúdo extraído do PDF:
            {extracted_text}
            
            Sua tarefa:
            1. Faça um RESUMO CLARO e ÚTIL do documento
            2. Identifique os PONTOS PRINCIPAIS
            3. Se possível, forneça ORIENTAÇÕES ou ESCLARECIMENTOS sobre o conteúdo
            4. SEMPRE termine perguntando: "Isso esclareceu sua dúvida ou você gostaria de falar com um especialista?"
            
            APENAS responda "ENCAMINHAR_PARA_AGENTE" se:
            - For um documento muito técnico/jurídico que você não consegue interpretar
            - For um contrato ou documento oficial que requer análise especializada
            - O conteúdo for ilegível ou corrompido
            
            Resposta (sempre inclua o resumo + pergunta de follow-up):
            """
            
            try:
                logger.info("Chamando Nova Pro para analisar PDF")
                response = self._call_bedrock_text(prompt)
                logger.info(f"Nova Pro response received: {len(response)} caracteres")
            except Exception as bedrock_error:
                logger.error(f"Erro no Nova Pro: {str(bedrock_error)}")
                return {
                    'should_forward_to_connect': True, 
                    'bedrock_response': "Analisei seu documento mas tive dificuldades para processar. Vou conectá-lo com um especialista! 📄👥"
                }
            
            if "ENCAMINHAR_PARA_AGENTE" in response:
                logger.info("Nova Pro decidiu encaminhar para agente")
                return {
                    'should_forward_to_connect': True,
                    'bedrock_response': "Analisei seu documento e vou conectá-lo com um especialista para uma análise mais detalhada! 📄👥",
                    'conversation_context': f"IA analisou PDF com mensagem '{message_text}'. Conteúdo extraído: {extracted_text[:500]}... IA determinou que requer especialista."
                }
            else:
                logger.info("Nova Pro forneceu resposta direta")
                return {
                    'should_forward_to_connect': False,
                    'bedrock_response': f"📄 {response}",
                    'pdf_processed': True,
                    'extracted_text': extracted_text[:1000]  # Guardar para contexto futuro
                }
                
        except Exception as e:
            logger.error(f"Erro geral ao processar PDF: {str(e)}")
            return {
                'should_forward_to_connect': True, 
                'bedrock_response': "Tive dificuldades para processar seu documento. Vou conectá-lo com um especialista! 📄👥"
            }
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
    
    def _call_bedrock_text(self, prompt: str) -> str:
        """Chama Amazon Nova Pro para processamento de texto"""
        try:
            body = {
                "messages": [
                    {
                        "role": "user",
                        "content": [
                            {
                                "text": prompt
                            }
                        ]
                    }
                ],
                "inferenceConfig": {
                    "max_new_tokens": 1000,
                    "temperature": 0.7
                }
            }
            
            response = self.bedrock_runtime.invoke_model(
                modelId=self.text_model_id,
                body=json.dumps(body)
            )
            
            response_body = json.loads(response['body'].read())
            return response_body['output']['message']['content'][0]['text']
            
        except Exception as e:
            logger.error(f"Erro ao chamar Nova Pro texto: {str(e)}")
            raise e
    
    def _call_bedrock_vision(self, prompt: str, image_bytes: bytes) -> str:
        """Chama Amazon Nova Pro para processamento de imagem"""
        try:
            # Codificar imagem em base64
            image_base64 = base64.b64encode(image_bytes).decode('utf-8')
            
            body = {
                "messages": [
                    {
                        "role": "user",
                        "content": [
                            {
                                "text": prompt
                            },
                            {
                                "image": {
                                    "format": "jpeg",
                                    "source": {
                                        "bytes": image_base64
                                    }
                                }
                            }
                        ]
                    }
                ],
                "inferenceConfig": {
                    "max_new_tokens": 1000,
                    "temperature": 0.7
                }
            }
            
            response = self.bedrock_runtime.invoke_model(
                modelId=self.vision_model_id,
                body=json.dumps(body)
            )
            
            response_body = json.loads(response['body'].read())
            return response_body['output']['message']['content'][0]['text']
            
        except Exception as e:
            logger.error(f"Erro ao chamar Nova Pro vision: {str(e)}")
            raise e
