import org.hibernate.validator.HibernateValidator;

import javax.validation.ConstraintViolation;
import javax.validation.Validation;
import javax.validation.Validator;
import javax.validation.ValidatorFactory;
import javax.validation.constraints.Email;
import java.io.BufferedReader;
import java.io.FileDescriptor;
import java.io.FileOutputStream;
import java.io.InputStreamReader;
import java.io.PrintStream;
import java.nio.charset.StandardCharsets;
import java.util.Base64;
import java.util.Set;

/** One case per stdin line: the value as base64 (- is null, _ the empty string).  Prints OK when
 *  Hibernate Validator's @Email accepts it, FAIL when it does not. */
public class EmailValidatorOracle {
    public static class Bean {
        @Email
        String email;
    }

    public static void main(String[] args) throws Exception {
        PrintStream out = new PrintStream(new FileOutputStream(FileDescriptor.out), true, "UTF-8");
        BufferedReader in = new BufferedReader(new InputStreamReader(System.in, "UTF-8"));
        ValidatorFactory factory = Validation.byProvider(HibernateValidator.class).configure().buildValidatorFactory();
        Validator validator = factory.getValidator();
        String line;
        while ((line = in.readLine()) != null) {
            Bean bean = new Bean();
            bean.email = line.equals("-") ? null : line.equals("_") ? "" : new String(Base64.getDecoder().decode(line), StandardCharsets.UTF_8);
            Set<ConstraintViolation<Bean>> violations = validator.validate(bean);
            out.println(violations.isEmpty() ? "OK" : "FAIL");
        }
        factory.close();
    }
}
