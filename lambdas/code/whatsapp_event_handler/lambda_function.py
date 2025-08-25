import json, decimal
import os
import logging

from whatsapp import WhatsappService, WhatsappMessage
from transcribe import TranscribeService
from connections_service import ConnectionsService
from connect_chat_service import ChatService
from bedrock_service import BedrockService

# Configurar logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

transcribe_service = TranscribeService()
bedrock_service = BedrockService()

def get_extension_by_file_type(file_type):
    if "jpeg" in file_type: return "jpeg"
    if "png" in file_type: return "png"
    return "unknown"


def process_message_direct_to_connect(chat: ChatService, connections: ConnectionsService, message: WhatsappMessage, existing_contact: dict):
    """Envia mensagem diretamente para Connect quando já existe conexão ativa"""
    try:
        logger.info(f"Enviando mensagem diretamente para Connect - ContactId: {existing_contact.get('contactId')}")
        
        # Processar anexo se existir
        if message.attachment and message.attachment.get("location"):
            attachment_data = process_attachment(chat, connections, message)
            # Upload do anexo para Connect
            if attachment_data and attachment_data.get("content"):
                upload_attachment_to_connect(chat, connections, message, attachment_data)
        
        # Obter texto da mensagem
        text = message.get_text()
        if message.transcription:
            text = message.transcription
            logger.info(f"Audio transcribed for Connect: {text}")
        
        # Enviar mensagem para Connect
        if text:
            newContactId, newParticipantToken, newConnectionToken = (
                chat.send_message_with_retry_connection(
                    text, message, existing_contact["connectionToken"]
                )
            )
            
            # Se conexão foi renovada, atualizar
            if newContactId:
                connections.remove_contactId(existing_contact["contactId"])
                customer_name = message.message.get("customer_name", "NN")
                connections.update_contact(
                    message.phone_number,
                    "Whatsapp",
                    newContactId,
                    newParticipantToken,
                    newConnectionToken,
                    customer_name,
                    message.phone_number_id,
                )
        
        message.reaction("💬")  # Indica que foi enviado para Connect
        
    except Exception as e:
        logger.error(f"Erro ao enviar mensagem diretamente para Connect: {str(e)}")
        # Em caso de erro, remover conexão e tentar novamente
        connections.remove_contactId(existing_contact["contactId"])
        process_message_with_bedrock(chat, connections, message)


def process_attachment(chat: ChatService, connections, message: WhatsappMessage):
    """Processa anexos e prepara para análise do Bedrock"""
    contact = connections.get_contact(message.phone_number)
    attach = message.attachment
    
    logger.info(f"Processing attachment:")
    logger.info(f"Location: {attach.get('location')}")
    logger.info(f"mime_type: {attach.get('mime_type')}")
    logger.info(f"filename: {attach.get('filename')}")
    
    file_type = attach.get("mime_type")
    file_content = attach.get("content")
    file_name = attach.get("filename")
    audio = message.message.get("audio")

    if audio:
        file_name = "voice.ogg"
        # Transcrever áudio primeiro
        if attach.get("location"):
            logger.info("Transcribing audio...")
            transcription = transcribe_service.transcribe(attach.get("location"))
            message.add_transcription(transcription)
            # Adicionar transcrição ao attachment para o Bedrock
            attach['transcription'] = transcription

    if not file_name:
        file_name = f"file.{get_extension_by_file_type(attach.get('mimeType'))}"

    return attach


def process_message_with_bedrock(chat: ChatService, connections: ConnectionsService, message: WhatsappMessage):
    """Processa mensagem primeiro com Bedrock, depois decide se encaminha para Connect"""
    
    message.mark_as_read()
    
    # IMPORTANTE: Verificar se já existe conexão ativa com Connect
    existing_contact = connections.get_contact(message.phone_number)
    if existing_contact and existing_contact.get("connectionToken"):
        logger.info(f"Conexão encontrada para {message.phone_number}, enviando diretamente para Connect")
        
        # Tentar enviar para Connect, se falhar, remover conexão e processar com Bedrock
        try:
            process_message_direct_to_connect(chat, connections, message, existing_contact)
            return
        except Exception as e:
            logger.warning(f"Erro ao enviar para Connect, conexão pode ter expirado: {str(e)}")
            connections.remove_contactId(existing_contact["contactId"])
            # Continuar processando com Bedrock abaixo
    
    message.reaction("🤖")  # Indica que está sendo processado pelo AI
    
    # Processar anexo se existir
    attachment_data = None
    if message.attachment and message.attachment.get("location"):
        attachment_data = process_attachment(chat, connections, message)
    
    # Obter texto da mensagem
    text = message.get_text()
    if message.transcription:
        text = message.transcription
        logger.info(f"Audio transcribed: {text}")
    
    customer_name = message.message.get("customer_name", "NN")
    
    try:
        # Processar com Bedrock primeiro
        logger.info(f"Processing message with Bedrock for {message.phone_number}")
        bedrock_result = bedrock_service.process_message(
            message_text=text or "Mensagem com anexo",
            attachment=attachment_data,
            phone_number=message.phone_number
        )
        
        # Se Bedrock pode responder diretamente
        if not bedrock_result.get('should_forward_to_connect', True):
            bedrock_response = bedrock_result.get('bedrock_response')
            if bedrock_response:
                logger.info("Bedrock provided direct response")
                message.text_reply(f"🤖 {bedrock_response}")
                message.reaction("✅")
                return
        
        # Se chegou aqui, precisa encaminhar para Connect
        logger.info("Forwarding to Amazon Connect")
        
        # IMPORTANTE: Enviar mensagem de aviso para o cliente ANTES de transferir
        if bedrock_result.get('bedrock_response'):
            logger.info("Sending Bedrock response to client before transfer")
            message.text_reply(f"🤖 {bedrock_result['bedrock_response']}")
            message.reaction("🔄")  # Reação indicando transferência
        
        # Preparar contexto detalhado da conversa com IA para o agente
        bedrock_context = ""
        if bedrock_result.get('bedrock_response'):
            conversation_context = bedrock_result.get('conversation_context', 'IA processou a mensagem e determinou necessidade de agente')
            bedrock_context = f"""
=== HISTÓRICO DA CONVERSA COM IA ===
{conversation_context}
IA respondeu ao cliente: "{bedrock_result['bedrock_response']}"
=====================================

"""
        
        # Mensagem para o agente com contexto completo
        enhanced_text = f"{bedrock_context}Mensagem atual do cliente: {text or 'Nova conversa com anexo'}"
        
        # Processar com Connect
        contact = connections.get_contact(message.phone_number)
        newContactId = None
        
        if contact:
            logger.info(f"Found existing connection for {message.phone_number}")
            if enhanced_text:
                newContactId, newParticipantToken, newConnectionToken = (
                    chat.send_message_with_retry_connection(
                        enhanced_text, message, contact["connectionToken"]
                    )
                )
                if newContactId: 
                    connections.remove_contactId(contact["contactId"])
        else:
            logger.info("Creating new contact")
            newContactId, newParticipantToken, newConnectionToken = chat.start_chat_and_stream(
                enhanced_text,
                message.phone_number,
                "Whatsapp",
                customer_name,
                message.phone_number_id,
            )
        
        if newContactId:
            connections.update_contact(
                message.phone_number,
                "Whatsapp",
                newContactId,
                newParticipantToken,
                newConnectionToken,
                customer_name,
                message.phone_number_id,
            )
            
            # Enviar anexo para Connect se existir
            if attachment_data and attachment_data.get("content"):
                upload_attachment_to_connect(chat, connections, message, attachment_data)
        
        message.reaction("👥")  # Indica que foi encaminhado para agente
        
    except Exception as e:
        logger.error(f"Error processing message with Bedrock: {str(e)}")
        # Em caso de erro, processar normalmente sem Bedrock
        process_message_fallback(chat, connections, message)


def upload_attachment_to_connect(chat: ChatService, connections: ConnectionsService, 
                                message: WhatsappMessage, attachment_data: dict):
    """Upload de anexo para o Connect"""
    try:
        contact = connections.get_contact(message.phone_number)
        if contact and contact.get("connectionToken"):
            file_content = attachment_data.get("content")
            file_name = attachment_data.get("filename", "file")
            file_type = attachment_data.get("mime_type")
            
            kwargs = dict(
                fileContents=file_content,
                fileName=file_name,
                fileType=file_type,
            )
            
            logger.info(f"Uploading attachment: {file_name} {file_type}")
            attachment_id, error_str = chat.attach_file(
                **kwargs, ConnectionToken=contact["connectionToken"]
            )
            
            if attachment_id:
                logger.info(f"Successfully uploaded attachment: {attachment_id}")
                message.reaction("📎")
            else:
                logger.error("Failed to upload attachment")
                message.reaction("❌")
                chat.send_message(f"[{error_str}]", contact["connectionToken"])
    except Exception as e:
        logger.error(f"Error uploading attachment: {str(e)}")
        message.reaction("❌")


def process_message_fallback(chat: ChatService, connections: ConnectionsService, message: WhatsappMessage):
    """Fallback para processamento original sem Bedrock"""
    logger.info("Using fallback processing (original method)")
    
    message.mark_as_read()
    
    # IMPORTANTE: Verificar se já existe conexão ativa com Connect
    existing_contact = connections.get_contact(message.phone_number)
    if existing_contact and existing_contact.get("connectionToken"):
        logger.info(f"Conexão ativa encontrada para {message.phone_number}, enviando diretamente para Connect")
        process_message_direct_to_connect(chat, connections, message, existing_contact)
        return
    
    message.reaction("👀")
    
    if message.attachment and message.attachment.get("location"):
        process_attachment(chat, connections, message)

    contact = connections.get_contact(message.phone_number)
    text = message.get_text()

    if message.transcription:
        message.text_reply(f"🔊_{message.transcription}_")
        text = message.transcription

    customer_name = message.message.get("customer_name", "NN")
    newContactId = None

    if contact:
        logger.info(f"Found existing connection for {message.phone_number}")
        if text:
            newContactId, newParticipantToken, newConnectionToken = (
                chat.send_message_with_retry_connection(
                    text, message, contact["connectionToken"]
                )
            )
            if newContactId: 
                connections.remove_contactId(contact["contactId"])
    else:
        logger.info("Creating new contact")
        newContactId, newParticipantToken, newConnectionToken = chat.start_chat_and_stream(
            text or "New conversation with attachment",
            message.phone_number,
            "Whatsapp",
            customer_name,
            message.phone_number_id,
        )
    
    if newContactId:
        connections.update_contact(
            message.phone_number,
            "Whatsapp",
            newContactId,
            newParticipantToken,
            newConnectionToken,
            customer_name,
            message.phone_number_id,
        )

    message.reaction("✅")


def process_record(chat, connections, record):
    """Processa record do SNS"""
    sns = record.get("Sns", {})
    sns_message_str = sns.get("Message", "{}")
    sns_message = json.loads(sns_message_str, parse_float=decimal.Decimal)
    logger.info(f"Processing message: {sns_message}")
    
    whatsapp = WhatsappService(sns_message)
    for message in whatsapp.messages:
        # Usar processamento com Bedrock se habilitado
        use_bedrock = os.environ.get('USE_BEDROCK', 'true').lower() == 'true'
        
        if use_bedrock:
            process_message_with_bedrock(chat, connections, message)
        else:
            process_message_fallback(chat, connections, message)


def lambda_handler(event, context):
    """Handler principal da Lambda"""
    records = event.get("Records", [])
    connections = ConnectionsService(os.environ.get("TABLE_NAME"))
    chat = ChatService(
        instance_id=os.environ.get("INSTANCE_ID"),
        contact_flow_id=os.environ.get("CONTACT_FLOW_ID"),
        chat_duration_minutes=int(os.environ.get("CHAT_DURATION_MINUTES", 60)),
        topic_arn=os.environ.get("TOPIC_ARN"),
    )
    
    for record in records:
        try:
            process_record(chat, connections, record)
        except Exception as e:
            logger.error(f"Error processing record: {str(e)}")
            # Continue processando outros records mesmo se um falhar
            continue
    
    return {
        'statusCode': 200,
        'body': json.dumps('Messages processed successfully')
    }
