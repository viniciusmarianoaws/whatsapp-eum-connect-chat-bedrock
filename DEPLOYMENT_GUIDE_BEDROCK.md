# Guia de Deployment - WhatsApp + Amazon Connect + Bedrock Claude 3.5 Sonnet

## Visão Geral

Esta versão aprimorada integra **Amazon Bedrock com Claude 3.5 Sonnet** para processar mensagens de WhatsApp antes de encaminhar para Amazon Connect. Suporta:

- ✅ **Texto**: Análise inteligente com Claude 3.5 Sonnet
- ✅ **Imagens**: Rekognition + Bedrock Vision
- ✅ **Vídeos**: Extração de frames + análise visual
- ✅ **Áudio**: Transcrição + análise de conteúdo
- ✅ **PDF**: Textract + análise de documentos

## Pré-requisitos

### 1. Conta AWS configurada
```bash
aws configure
# Região: us-east-1 (obrigatório para Bedrock)
```

### 2. Acesso ao Bedrock
- Acesse o console do Bedrock em us-east-1
- Solicite acesso ao modelo: `anthropic.claude-3-5-sonnet-20240620-v1:0`
- Aguarde aprovação (pode levar algumas horas)

### 3. Amazon Connect configurado
- Instance ID do Connect
- Contact Flow ID configurado

### 4. WhatsApp Business Account
- Configurado no AWS End User Messaging

## Instalação

### 1. Instalar dependências
```bash
cd generative-ai-ml-latam-samples/samples/whatsapp-eum-connect-chat/

# Instalar dependências Python
pip install -r requirements-enhanced.txt

# Instalar CDK se não tiver
npm install -g aws-cdk
```

### 2. Configurar variáveis de ambiente
```bash
# Editar os valores no stack
export INSTANCE_ID="sua-instance-id-do-connect"
export CONTACT_FLOW_ID="seu-contact-flow-id"
```

### 3. Substituir arquivos principais

**Substituir lambda_function.py:**
```bash
cp lambdas/code/whatsapp_event_handler/lambda_function_with_bedrock.py \
   lambdas/code/whatsapp_event_handler/lambda_function.py
```

**Adicionar serviço Bedrock:**
```bash
cp lambdas/code/whatsapp_event_handler/bedrock_service_enhanced.py \
   lambdas/code/whatsapp_event_handler/bedrock_service.py
```

**Usar stack atualizado:**
```bash
cp whatsapp_eum_connect_chat/whatsapp_eum_connect_chat_stack_claude35.py \
   whatsapp_eum_connect_chat/whatsapp_eum_connect_chat_stack.py
```

### 4. Deploy
```bash
# Bootstrap CDK (primeira vez)
cdk bootstrap

# Deploy
cdk deploy
```

## Configuração Pós-Deploy

### 1. Configurar WhatsApp no EUM
1. Acesse AWS End User Messaging
2. Configure seu número do WhatsApp Business
3. Configure o webhook para o SNS Topic criado (veja outputs do CDK)

### 2. Configurar Amazon Connect
1. Configure o Contact Flow para receber chats
2. Configure agentes para atender chats

### 3. Testar integração
```bash
# Verificar logs da Lambda
aws logs tail /aws/lambda/[nome-da-lambda] --follow
```

## Como Funciona

### Fluxo de Mensagens

```
Cliente WhatsApp → EUM → SNS → Lambda → Bedrock Claude 3.5
                                           ↓
                                    Pode resolver?
                                    ↙         ↘
                            Sim: Resposta      Não: Amazon Connect
                            direta ao cliente  → Agente humano
```

### Tipos de Processamento

#### 1. Texto Simples
- Claude 3.5 Sonnet analisa e responde
- Encaminha para agente se solicitado ou complexo

#### 2. Imagens
- Rekognition detecta objetos/texto
- Claude 3.5 Vision analisa contexto
- Resposta inteligente baseada no conteúdo

#### 3. Vídeos
- OpenCV extrai frames principais
- Claude 3.5 Vision analisa frames
- Resposta baseada no conteúdo visual

#### 4. Áudio
- Amazon Transcribe converte para texto
- Claude 3.5 analisa transcrição
- Resposta contextual ao áudio

#### 5. PDF
- Textract extrai texto
- Claude 3.5 analisa documento
- Resposta sobre conteúdo do PDF

### Palavras-chave para Agente Humano

O sistema automaticamente encaminha para agente quando detecta:
- "falar com agente"
- "quero agente"
- "atendente"
- "operador"
- "pessoa real"
- "humano"
- "gerente"
- "supervisor"

## Monitoramento

### CloudWatch Logs
```bash
# Logs da Lambda principal
aws logs tail /aws/lambda/WhatsappEumConnectChatClaude35Stack-LWhatsappEventHandler --follow

# Logs do Connect
aws logs tail /aws/lambda/WhatsappEumConnectChatClaude35Stack-LConnectEventHandler --follow
```

### Métricas importantes
- Invocações da Lambda
- Erros do Bedrock
- Tempo de resposta
- Taxa de encaminhamento para agentes

## Custos Estimados

### Bedrock Claude 3.5 Sonnet (us-east-1)
- Input: $3.00 por 1M tokens
- Output: $15.00 por 1M tokens
- Imagens: $1.20 por 1K imagens

### Outros serviços
- Lambda: ~$0.20 por 1M requests
- Textract: $1.50 por 1K páginas
- Rekognition: $1.00 por 1K imagens
- Transcribe: $0.024 por minuto

## Troubleshooting

### Erro: "Access denied to Bedrock"
```bash
# Verificar se modelo está aprovado
aws bedrock list-foundation-models --region us-east-1 --query 'modelSummaries[?contains(modelId, `claude-3-5-sonnet`)]'
```

### Erro: "OpenCV not found"
```bash
# Instalar OpenCV
pip install opencv-python-headless
```

### Lambda timeout
- Aumentar timeout para 5 minutos (processamento de vídeo)
- Verificar tamanho dos arquivos de mídia

### Bedrock não responde
- Verificar região (deve ser us-east-1)
- Verificar permissões IAM
- Verificar se modelo está aprovado

## Customização

### Alterar comportamento do Bedrock
Edite `bedrock_service.py`:
- Modifique prompts para seu caso de uso
- Ajuste critérios de encaminhamento
- Adicione novos tipos de mídia

### Alterar modelo
No stack CDK, altere:
```python
"BEDROCK_TEXT_MODEL_ID", "anthropic.claude-3-haiku-20240307-v1:0"  # Mais barato
```

### Desabilitar Bedrock
```python
"USE_BEDROCK", "false"  # Volta ao comportamento original
```

## Suporte

Para problemas específicos:
1. Verifique logs do CloudWatch
2. Teste cada componente isoladamente
3. Verifique permissões IAM
4. Confirme aprovação dos modelos Bedrock
