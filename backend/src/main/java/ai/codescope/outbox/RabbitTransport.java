package ai.codescope.outbox;

import ai.codescope.observability.TraceLink;
import com.rabbitmq.client.AMQP;
import com.rabbitmq.client.Channel;
import com.rabbitmq.client.ConnectionFactory;
import java.nio.charset.StandardCharsets;
import java.util.Map;
import java.util.UUID;
import java.util.concurrent.atomic.AtomicBoolean;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Component;

@Component
public class RabbitTransport implements EventTransport {
    public static final String EXCHANGE = "codescope.analysis";
    public static final String QUEUE = "codescope.analysis.requested.v2";
    public static final String ROUTING_KEY = "requested.v2";
    private final ConnectionFactory factory = new ConnectionFactory();
    private final TraceLink traces;

    public RabbitTransport(@Value("${codescope.rabbit.host}") String host,
                           @Value("${codescope.rabbit.port}") int port,
                           @Value("${codescope.rabbit.username}") String username,
                           @Value("${codescope.rabbit.password}") String password,
                           @Value("${codescope.rabbit.virtual-host}") String virtualHost, TraceLink traces) {
        this.traces = traces;
        factory.setHost(host); factory.setPort(port); factory.setUsername(username); factory.setPassword(password);
        factory.setVirtualHost(virtualHost);
        factory.setConnectionTimeout(2000); factory.setHandshakeTimeout(3000);
        factory.setAutomaticRecoveryEnabled(false);
    }

    public static void declareTopology(Channel channel) throws Exception {
        channel.exchangeDeclare(EXCHANGE, "direct", true);
        channel.exchangeDeclare("codescope.dlx", "direct", true);
        channel.queueDeclare("codescope.analysis.dlq", true, false, false, null);
        channel.queueBind("codescope.analysis.dlq", "codescope.dlx", "failed");
        channel.queueDeclare(QUEUE, true, false, false, Map.of(
                "x-dead-letter-exchange", "codescope.dlx", "x-dead-letter-routing-key", "failed",
                "x-max-length", 10000, "x-overflow", "reject-publish"));
        channel.queueBind(QUEUE, EXCHANGE, ROUTING_KEY);
    }

    @Override
    public void publish(UUID eventId, String eventType, String payload) throws Exception {
        try (var connection = factory.newConnection("codescope-outbox"); var channel = connection.createChannel()) {
            declareTopology(channel);
            channel.confirmSelect();
            String traceparent = traces.current();
            AtomicBoolean returned = new AtomicBoolean();
            channel.addReturnListener(message -> returned.set(true));
            channel.basicPublish(EXCHANGE, ROUTING_KEY, true, new AMQP.BasicProperties.Builder()
                    .contentType("application/json").contentEncoding("utf-8").deliveryMode(2)
                    .messageId(eventId.toString()).type(eventType)
                    .headers(traceparent == null ? Map.of() : Map.of("traceparent", traceparent)).build(), payload.getBytes(StandardCharsets.UTF_8));
            channel.waitForConfirmsOrDie(3000);
            if (returned.get()) throw new IllegalStateException("Broker returned unroutable message");
        }
    }
}
