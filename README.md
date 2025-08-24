# WhatsApp EUM Connect Chat com Amazon Bedrock

Sistema inteligente de atendimento via WhatsApp que integra **Amazon Bedrock (Nova Pro)**, **Amazon Connect**, **Amazon Transcribe** e **Amazon Textract** para fornecer respostas automatizadas antes de encaminhar para agentes humanos.

## 🚀 Funcionalidades

### 📱 **Processamento Multimodal**
- ✅ **Texto** → Resposta direta do Nova Pro
- ✅ **Áudio** → Transcribe (pt-BR) + Nova Pro
- ✅ **Imagens** → Rekognition + Nova Pro Vision
- ✅ **PDFs** → Textract/Nova Pro + Resumo automático
- ✅ **Vídeos** → Nova Pro processa nativamente

### 🤖 **IA Inteligente**
- **Amazon Nova Pro** para processamento de texto e visão
- **Respostas contextuais** e personalizadas
- **Fallback inteligente** para PDFs problemáticos
- **Follow-up automático** com pergunta se resolveu a dúvida

### 👥 **Integração com Agentes**
- **Transferência inteligente** quando necessário
- **Contexto completo** da conversa com IA passado para o agente
- **Histórico detalhado** de todas as interações

## 🏗️ Arquitetura

```
WhatsApp → EUM → SNS → Lambda → Bedrock Nova Pro
                              ↓
                         Amazon Connect (se necessário)
```

### **Componentes AWS**
- **Amazon EUM (End User Messaging)** - Webhook WhatsApp
- **AWS Lambda** - Processamento das mensagens
- **Amazon Bedrock** - IA (Nova Pro)
- **Amazon Connect** - Chat com agentes
- **Amazon Transcribe** - Conversão áudio para texto
- **Amazon Textract** - Extração de texto de PDFs
- **Amazon Rekognition** - Análise de imagens
- **Amazon S3** - Armazenamento de arquivos
- **Amazon DynamoDB** - Controle de sessões
- **Amazon SNS** - Mensageria

## 📋 Pré-requisitos

- **AWS CLI** configurado
- **Node.js** 18+ e **npm**
- **Python** 3.12+
- **AWS CDK** v2
- **Conta WhatsApp Business** configurada no EUM

## 🛠️ Instalação

### 1. **Clonar o repositório**
```bash
git clone <seu-repo>
cd whatsapp-eum-connect-chat
```

### 2. **Instalar dependências**
```bash
# CDK
npm install

# Python
python -m venv venv
source venv/bin/activate  # Linux/Mac
# ou
venv\Scripts\activate     # Windows

pip install -r requirements.txt
```

### 3. **Configurar AWS**
```bash
aws configure
cdk bootstrap
```

### 4. **Deploy**
```bash
cdk deploy --require-approval never
```

## ⚙️ Configuração

### **1. Amazon EUM (WhatsApp)**
1. Configure seu número do WhatsApp no EUM
2. Configure o webhook para o SNS Topic (será exibido no output do CDK)
3. Ative os eventos: `message received`, `message status updates`, `media received`

### **2. Amazon Connect**
1. Crie uma instância do Connect
2. Configure o Contact Flow
3. Atualize o `INSTANCE_ID` e `CONTACT_FLOW_ID` no código

### **3. Amazon Bedrock**
1. Ative o modelo **Amazon Nova Pro** na região us-east-1
2. Configure as permissões necessárias

## 🎯 Como Funciona

### **Fluxo de Mensagem**
1. **Cliente envia mensagem** no WhatsApp
2. **EUM recebe** e envia para SNS
3. **Lambda processa** com Nova Pro
4. **Se IA pode responder** → Resposta direta
5. **Se precisa de agente** → Transfere com contexto

### **Exemplo de Uso**

**Pergunta Simples:**
```
Cliente: "Qual a diferença entre uma bola e um quadrado?"
🤖 IA: "Uma bola é redonda e tridimensional, enquanto um quadrado..."
```

**Pergunta Complexa:**
```
Cliente: "Quero cancelar meu contrato"
🤖 IA: "Vou conectá-lo com um especialista que poderá ajudá-lo!"
👥 Agente recebe: [Contexto completo da conversa]
```

## 📊 Monitoramento

- **CloudWatch Logs** - Logs detalhados de todas as operações
- **X-Ray Tracing** - Rastreamento de requisições
- **CloudWatch Metrics** - Métricas de performance

## 🔧 Personalização

### **Modificar Prompts**
Edite os prompts em `lambdas/code/whatsapp_event_handler/bedrock_service.py`

### **Adicionar Novos Tipos de Arquivo**
Implemente novos processadores na classe `BedrockService`

### **Configurar Idiomas**
Modifique `language_code` em `transcribe.py` para outros idiomas

## 📝 Logs e Debug

### **Verificar Logs**
```bash
aws logs tail /aws/lambda/whatsapp-eum-connect-chat-LWhatsappHandler --follow
```

### **Debug Mode**
Os logs incluem informações detalhadas sobre:
- Processamento de mensagens
- Decisões da IA
- Transferências para agentes
- Erros e fallbacks

## 🚀 Deploy em Produção

1. **Configure variáveis de ambiente** adequadas
2. **Ajuste timeouts** da Lambda se necessário
3. **Configure alertas** no CloudWatch
4. **Teste todos os fluxos** antes de ir ao ar

## 📞 Suporte

Para dúvidas ou problemas:
1. Verifique os logs no CloudWatch
2. Consulte a documentação da AWS
3. Abra uma issue neste repositório

## 📄 Licença

Este projeto está sob a licença MIT. Veja o arquivo `LICENSE` para mais detalhes.

---

**Desenvolvido por:** Vinicius Mariano  
**Email:** vinicius_mariano@live.com  
**Data:** Agosto 2025
