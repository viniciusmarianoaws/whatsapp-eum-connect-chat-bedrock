from aws_cdk import (
    RemovalPolicy,
    Stack,
    aws_s3 as s3,
    aws_iam as iam,
    CfnOutput,
    aws_sns as sns,
    Duration,
)
from constructs import Construct

from lambdas import Lambdas
from topic import Topic
from databases import Tables


INSTANCE_ID = "03211db2-e049-49b4-8300-30e9b3b28bbd"
CONTACT_FLOW_ID = "acac7102-4d5d-4f5d-963f-2193c0c67eff"
CHAT_DURATION_MINUTES = 60


class WhatsappEumConnectChatStack(Stack):

    def __init__(self, scope: Construct, construct_id: str, **kwargs) -> None:
        super().__init__(scope, construct_id, **kwargs)

        stk = Stack.of(self)
        region = stk.region
        account_id = stk.account

        lambda_functions = Lambdas(self, "L")
        sns_topic_in = Topic(self,"IN",lambda_function=lambda_functions.whatsapp_event_handler)
        sns_topic_out = Topic(self, "OUT", lambda_function=lambda_functions.connect_event_handler)

        tables = Tables(self, "T")
        
        # S3 bucket para armazenar mídia
        s3_bucket = s3.Bucket(
            self, 
            "S3", 
            removal_policy=RemovalPolicy.DESTROY,
            cors=[
                s3.CorsRule(
                    allowed_methods=[s3.HttpMethods.GET, s3.HttpMethods.PUT, s3.HttpMethods.POST],
                    allowed_origins=["*"],
                    allowed_headers=["*"]
                )
            ]
        )

        # Lambda 1 Environment Variables (WhatsApp Event Handler)
        lambda_functions.whatsapp_event_handler.add_environment(
            "TABLE_NAME", tables.active_connections.table_name
        )
        lambda_functions.whatsapp_event_handler.add_environment(
            "BUCKET_NAME", s3_bucket.bucket_name
        )
        lambda_functions.whatsapp_event_handler.add_environment(
            "VOICE_PREFIX", "voice_"
        )
        lambda_functions.whatsapp_event_handler.add_environment(
            "INSTANCE_ID", INSTANCE_ID
        )
        lambda_functions.whatsapp_event_handler.add_environment(
            "CONTACT_FLOW_ID", CONTACT_FLOW_ID
        )
        lambda_functions.whatsapp_event_handler.add_environment(
            "CHAT_DURATION_MINUTES", str(CHAT_DURATION_MINUTES)
        )
        lambda_functions.whatsapp_event_handler.add_environment(
            "TOPIC_ARN", sns_topic_out.topic.topic_arn
        )
        
        # Bedrock Environment Variables - Amazon Nova Pro
        lambda_functions.whatsapp_event_handler.add_environment(
            "USE_BEDROCK", "true"
        )
        lambda_functions.whatsapp_event_handler.add_environment(
            "BEDROCK_TEXT_MODEL_ID", "amazon.nova-pro-v1:0"
        )
        lambda_functions.whatsapp_event_handler.add_environment(
            "BEDROCK_VISION_MODEL_ID", "amazon.nova-pro-v1:0"
        )
        lambda_functions.whatsapp_event_handler.add_environment(
            "BEDROCK_REGION", "us-east-1"
        )

        # WhatsApp and Social Messaging permissions
        lambda_functions.whatsapp_event_handler.add_to_role_policy(
            iam.PolicyStatement(
                actions=[
                    "social-messaging:SendWhatsAppMessage",
                    "social-messaging:GetWhatsAppMessageMedia",
                ],
                resources=[
                    f"arn:aws:social-messaging:{region}:{account_id}:phone-number-id/*"
                ],
            )
        )
        
        # Transcribe permissions
        lambda_functions.whatsapp_event_handler.add_to_role_policy(
            iam.PolicyStatement(actions=["transcribe:*"], resources=["*"])
        )

        # Bedrock permissions - Amazon Nova Pro
        lambda_functions.whatsapp_event_handler.add_to_role_policy(
            iam.PolicyStatement(
                actions=[
                    "bedrock:InvokeModel",
                    "bedrock:InvokeModelWithResponseStream",
                ],
                resources=[
                    f"arn:aws:bedrock:us-east-1::foundation-model/amazon.nova-pro-v1:0",
                    f"arn:aws:bedrock:us-east-1::foundation-model/amazon.nova-lite-v1:0",
                    f"arn:aws:bedrock:us-east-1::foundation-model/amazon.nova-premier-v1:0",
                ]
            )
        )

        # Textract permissions for PDF processing
        lambda_functions.whatsapp_event_handler.add_to_role_policy(
            iam.PolicyStatement(
                actions=[
                    "textract:DetectDocumentText",
                    "textract:AnalyzeDocument",
                    "textract:StartDocumentTextDetection",
                    "textract:GetDocumentTextDetection",
                ],
                resources=["*"]
            )
        )

        # Rekognition permissions for image analysis
        lambda_functions.whatsapp_event_handler.add_to_role_policy(
            iam.PolicyStatement(
                actions=[
                    "rekognition:DetectLabels",
                    "rekognition:DetectText",
                    "rekognition:DetectFaces",
                    "rekognition:RecognizeCelebrities",
                    "rekognition:DetectModerationLabels",
                ],
                resources=["*"]
            )
        )

        # S3 permissions
        s3_bucket.grant_read_write(lambda_functions.whatsapp_event_handler)

        # Connect permissions
        lambda_functions.whatsapp_event_handler.add_to_role_policy(
            iam.PolicyStatement(
                actions=[
                    "connect:StartChatContact", 
                    "connect:StartContactStreaming",
                    "connect:SendMessage",
                    "connect:CreateParticipantConnection",
                    "connect:DisconnectParticipant",
                ],
                resources=[
                    f"arn:aws:connect:*:{self.account}:instance/*",
                    f"arn:aws:connect:*:{self.account}:instance/*/contact/*",
                    f"arn:aws:connect:*:{self.account}:instance/*/contact-flow/*",
                ],
            )
        )

        # Connect Participant permissions for attachments
        lambda_functions.whatsapp_event_handler.add_to_role_policy(
            iam.PolicyStatement(
                actions=[
                    "connectparticipant:SendMessage",
                    "connectparticipant:SendEvent",
                    "connectparticipant:StartAttachmentUpload",
                    "connectparticipant:CompleteAttachmentUpload",
                ],
                resources=["*"]
            )
        )

        # SNS permissions
        lambda_functions.whatsapp_event_handler.add_to_role_policy(
            iam.PolicyStatement(
                actions=["sns:Publish"],
                resources=[sns_topic_out.topic.topic_arn]
            )
        )

        # Lambda 2 Permissions and Env (Connect Event Handler)
        lambda_functions.connect_event_handler.add_environment(
            "TABLE_NAME", tables.active_connections.table_name
        )

        lambda_functions.connect_event_handler.add_to_role_policy(
            iam.PolicyStatement(
                actions=[
                    "social-messaging:SendWhatsAppMessage",
                    "social-messaging:GetWhatsAppMessageMedia",
                ],
                resources=[
                    f"arn:aws:social-messaging:{region}:{account_id}:phone-number-id/*"
                ],
            )
        )

        # Tables permissions
        tables.active_connections.grant_full_access(
            lambda_functions.whatsapp_event_handler
        )
        tables.active_connections.grant_full_access(
            lambda_functions.connect_event_handler
        )

        # Principal permissions
        sns_topic_in.allow_principal("social-messaging.amazonaws.com")
        sns_topic_out.allow_principal("connect.amazonaws.com")

        # CloudWatch Logs permissions
        lambda_functions.whatsapp_event_handler.add_to_role_policy(
            iam.PolicyStatement(
                actions=[
                    "logs:CreateLogGroup",
                    "logs:CreateLogStream",
                    "logs:PutLogEvents",
                ],
                resources=[f"arn:aws:logs:{region}:{account_id}:*"]
            )
        )

        # Outputs
        CfnOutput(self, "TopicArn", value=sns_topic_in.topic.topic_arn)
        CfnOutput(self, "S3BucketName", value=s3_bucket.bucket_name)
        CfnOutput(self, "DynamoDBTableName", value=tables.active_connections.table_name)
        CfnOutput(
            self, 
            "BedrockModel", 
            value="Amazon Nova Pro (amazon.nova-pro-v1:0)"
        )
        CfnOutput(
            self,
            "SupportedMediaTypes",
            value="Text, Images, Audio, Video (native), PDF"
        )
