from aws_cdk import (
    RemovalPolicy,
    Stack,
    aws_s3 as s3,
    aws_iam as iam,
    CfnOutput,
    aws_sns as sns,
)
from constructs import Construct

from lambdas import Lambdas
from topic import Topic
from databases import Tables


INSTANCE_ID = "INSTANCE_ID"
CONTACT_FLOW_ID = "CONTACT_FLOW_ID"
CHAT_DURATION_MINUTES = 60


class WhatsappEumConnectChatWithBedrockStack(Stack):

    def __init__(self, scope: Construct, construct_id: str, **kwargs) -> None:
        super().__init__(scope, construct_id, **kwargs)

        stk = Stack.of(self)
        region = stk.region
        account_id = stk.account

        lambda_functions = Lambdas(self, "L")
        sns_topic_in = Topic(self,"IN",lambda_function=lambda_functions.whatsapp_event_handler)
        sns_topic_out = Topic(self, "OUT", lambda_function=lambda_functions.connect_event_handler)

        tables = Tables(self, "T")
        # amazonq-ignore-next-line
        s3_bucket = s3.Bucket(self, "S3", removal_policy=RemovalPolicy.DESTROY)

        # Lambda 1 Permissions and Env (WhatsApp Event Handler)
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
        
        # Bedrock Environment Variables
        lambda_functions.whatsapp_event_handler.add_environment(
            "USE_BEDROCK", "true"
        )
        lambda_functions.whatsapp_event_handler.add_environment(
            "BEDROCK_TEXT_MODEL_ID", "anthropic.claude-3-sonnet-20240229-v1:0"
        )
        lambda_functions.whatsapp_event_handler.add_environment(
            "BEDROCK_VISION_MODEL_ID", "anthropic.claude-3-sonnet-20240229-v1:0"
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

        # Bedrock permissions
        lambda_functions.whatsapp_event_handler.add_to_role_policy(
            iam.PolicyStatement(
                actions=[
                    "bedrock:InvokeModel",
                    "bedrock:InvokeModelWithResponseStream",
                ],
                resources=[
                    f"arn:aws:bedrock:{region}::foundation-model/anthropic.claude-3-sonnet-20240229-v1:0",
                    f"arn:aws:bedrock:{region}::foundation-model/anthropic.claude-3-haiku-20240307-v1:0",
                    f"arn:aws:bedrock:{region}::foundation-model/anthropic.claude-3-5-sonnet-20240620-v1:0",
                    f"arn:aws:bedrock:{region}::foundation-model/amazon.titan-text-express-v1",
                    f"arn:aws:bedrock:{region}::foundation-model/amazon.titan-text-lite-v1",
                ]
            )
        )

        # Textract permissions for PDF processing
        lambda_functions.whatsapp_event_handler.add_to_role_policy(
            iam.PolicyStatement(
                actions=[
                    "textract:DetectDocumentText",
                    "textract:AnalyzeDocument",
                ],
                resources=["*"]
            )
        )

        # Rekognition permissions for image/video analysis
        lambda_functions.whatsapp_event_handler.add_to_role_policy(
            iam.PolicyStatement(
                actions=[
                    "rekognition:DetectLabels",
                    "rekognition:DetectText",
                    "rekognition:DetectFaces",
                    "rekognition:RecognizeCelebrities",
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

        # SNS permissions for publishing messages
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
            "BedrockModelsUsed", 
            value="anthropic.claude-3-sonnet-20240229-v1:0"
        )
